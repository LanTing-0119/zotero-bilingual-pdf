import { Job, JobInput, ServiceAPI } from "./api";

const PLUGIN_ID = "bilingual-pdf@local.zotero";
const PREF_ROOT = "extensions.zotero.bilingualPDF.";
const IMPORT_POLL_MS = 3000;

class BilingualPDFPlugin {
  private rootURI = "";
  private api!: ServiceAPI;
  private windows = new Set<Window>();
  private pollTimer: any = null;
  private consentShown = false;
  private importing = new Set<string>();

  hooks = {
    onStartup: async (): Promise<void> => {
      this.rootURI = _globalThis.rootURI;
      await Promise.all([
        Zotero.initializationPromise,
        Zotero.unlockPromise,
        Zotero.uiReadyPromise,
      ]);
      const serviceURL =
        Zotero.Prefs.get(PREF_ROOT + "serviceURL", true) ||
        "http://127.0.0.1:23120";
      this.api = new ServiceAPI(serviceURL);
      this.pollTimer = Components.classes["@mozilla.org/timer;1"].createInstance(
        Components.interfaces.nsITimer,
      );
      this.pollTimer.initWithCallback(
        () => void this.importCompleted(),
        IMPORT_POLL_MS,
        Components.interfaces.nsITimer.TYPE_REPEATING_SLACK,
      );

      // Installing or enabling a plugin does not reload an already-open main
      // window, so register its UI explicitly after Zotero reports UI readiness.
      const openWindows =
        Zotero.getMainWindows?.() ||
        [Zotero.getMainWindow?.()].filter(Boolean);
      for (const window of openWindows) {
        await this.hooks.onMainWindowLoad(window);
      }
    },

    onMainWindowLoad: async (window: Window): Promise<void> => {
      if (this.windows.has(window)) return;
      this.windows.add(window);
      this.registerWindowUI(window);
    },

    onMainWindowUnload: async (window: Window): Promise<void> => {
      this.windows.delete(window);
    },

    onShutdown: (): void => {
      this.pollTimer?.cancel();
      this.pollTimer = null;
      for (const window of this.windows) this.removeWindowUI(window);
      this.windows.clear();
      delete Zotero.BilingualPDF;
    },
  };

  private registerWindowUI(window: Window): void {
    const document = window.document;
    const itemMenu = document.getElementById("zotero-itemmenu");
    if (itemMenu && !document.getElementById("bilingual-pdf-item-menu")) {
      const menu = document.createXULElement("menuitem");
      menu.id = "bilingual-pdf-item-menu";
      menu.setAttribute("label", "批量生成中文双语 PDF");
      menu.addEventListener("command", () => void this.submitSelection(window));
      itemMenu.appendChild(menu);

      const queueMenu = document.createXULElement("menuitem");
      queueMenu.id = "bilingual-pdf-item-queue-menu";
      queueMenu.setAttribute("label", "双语 PDF：任务队列");
      queueMenu.addEventListener("command", () => this.openQueue(window));
      itemMenu.appendChild(queueMenu);

      const settingsMenu = document.createXULElement("menuitem");
      settingsMenu.id = "bilingual-pdf-item-settings-menu";
      settingsMenu.setAttribute("label", "双语 PDF：API 设置");
      settingsMenu.addEventListener("command", () => this.openSettings(window));
      itemMenu.appendChild(settingsMenu);
    }

    const toolsPopup =
      document.getElementById("menu_ToolsPopup") ||
      document.getElementById("menu_toolsPopup");
    if (toolsPopup) {
      this.appendToolsItem(document, toolsPopup, "bilingual-pdf-queue-menu", "双语 PDF 任务队列", () =>
        this.openQueue(window),
      );
      this.appendToolsItem(document, toolsPopup, "bilingual-pdf-settings-menu", "双语 PDF 设置", () =>
        this.openSettings(window),
      );
    }
  }

  private appendToolsItem(
    document: Document,
    parent: Element,
    id: string,
    label: string,
    handler: () => void,
  ): void {
    if (document.getElementById(id)) return;
    const item = document.createXULElement("menuitem");
    item.id = id;
    item.setAttribute("label", label);
    item.addEventListener("command", handler);
    parent.appendChild(item);
  }

  private removeWindowUI(window: Window): void {
    for (const id of [
      "bilingual-pdf-item-menu",
      "bilingual-pdf-item-queue-menu",
      "bilingual-pdf-item-settings-menu",
      "bilingual-pdf-queue-menu",
      "bilingual-pdf-settings-menu",
    ]) {
      window.document.getElementById(id)?.remove();
    }
  }

  private async submitSelection(window: Window): Promise<void> {
    let health: any;
    try {
      health = await this.api.health();
    } catch {
      this.alert(
        window,
        "无法连接本地服务",
        "请先启动 Zotero Bilingual PDF 本地服务（127.0.0.1:23120）。",
      );
      return;
    }
    if (!health?.config?.ready) {
      this.openSettings(window);
      this.alert(
        window,
        "请先配置 API",
        "请在设置窗口中填写 Doc2X API Key 和 DeepSeek API Key，保存后再提交翻译任务。",
      );
      return;
    }
    if (!this.consentShown) {
      const accepted = Services.prompt.confirm(
        window,
        "隐私提示",
        "PDF 将上传至 Doc2X，提取的文字将发送至 DeepSeek。是否继续？",
      );
      if (!accepted) return;
      this.consentShown = true;
    }

    const selected = window.ZoteroPane?.getSelectedItems?.() || [];
    const attachments = await this.collectPDFAttachments(selected);
    if (!attachments.length) {
      this.alert(window, "没有 PDF", "所选条目中没有可用的本地 PDF 附件。");
      return;
    }
    const inputs: JobInput[] = [];
    for (const attachment of attachments) {
      const path = await attachment.getFilePathAsync();
      if (!path) continue;
      inputs.push({
        source_path: path,
        zotero_attachment_id: attachment.id,
        zotero_parent_id: attachment.parentID || 0,
        title: attachment.getField("title") || attachment.attachmentFilename || "PDF",
      });
    }
    if (!inputs.length) {
      this.alert(window, "没有本地文件", "PDF 附件尚未下载到本机。");
      return;
    }
    try {
      const result = await this.api.createJobs(inputs);
      this.openQueue(window);
      this.alert(
        window,
        "已加入队列",
        `新增 ${result.jobs.length} 篇，跳过 ${result.skipped_attachment_ids.length} 篇重复任务。`,
      );
    } catch (error) {
      this.alert(window, "提交失败", this.errorMessage(error));
    }
  }

  private async collectPDFAttachments(items: any[]): Promise<any[]> {
    const found = new Map<number, any>();
    for (const item of items) {
      if (item.isAttachment?.()) {
        if (this.isPDF(item)) found.set(item.id, item);
        continue;
      }
      if (!item.isRegularItem?.()) continue;
      const ids = item.getAttachments?.() || [];
      for (const attachment of Zotero.Items.get(ids)) {
        if (this.isPDF(attachment)) found.set(attachment.id, attachment);
      }
    }
    return [...found.values()];
  }

  private isPDF(item: any): boolean {
    return (
      item.attachmentContentType === "application/pdf" ||
      String(item.attachmentFilename || "").toLowerCase().endsWith(".pdf")
    );
  }

  private openQueue(window: Window): void {
    window.openDialog(
      "chrome://bilingual-pdf/content/queue.xhtml",
      "bilingual-pdf-queue",
      "chrome,centerscreen,resizable,width=820,height=560",
      {
        api: this.api,
        openSettings: () => this.openSettings(window),
      },
    );
  }

  private openSettings(window: Window): void {
    window.openDialog(
      "chrome://bilingual-pdf/content/settings.xhtml",
      "bilingual-pdf-settings",
      "chrome,centerscreen,resizable,width=620,height=520",
      { api: this.api },
    );
  }

  private async importCompleted(): Promise<void> {
    let jobs: Job[];
    try {
      jobs = await this.api.listJobs();
    } catch {
      return;
    }
    for (const job of jobs) {
      if (job.status !== "completed" || !job.output_path || this.importing.has(job.id)) continue;
      this.importing.add(job.id);
      try {
        const parent = job.zotero_parent_id
          ? Zotero.Items.get(job.zotero_parent_id)
          : null;
        if (job.zotero_parent_id && !parent) {
          throw new Error("Parent Zotero item no longer exists");
        }
        const options: Record<string, unknown> = {
          file: job.output_path,
          title: `${job.title.replace(/\.pdf$/i, "")}_zh-bilingual.pdf`,
          contentType: "application/pdf",
          saveOptions: { skipSelect: true },
        };
        if (parent) options.parentItemID = job.zotero_parent_id;
        await Zotero.Attachments.importFromFile(options);
        await this.api.markImported(job.id);
      } catch (error) {
        Zotero.logError(error);
      } finally {
        this.importing.delete(job.id);
      }
    }
  }

  private alert(window: Window, title: string, message: string): void {
    Services.prompt.alert(window, title, message);
  }

  private errorMessage(error: unknown): string {
    return error instanceof Error ? error.message : String(error);
  }
}

const plugin = new BilingualPDFPlugin();
Zotero.BilingualPDF = plugin;
