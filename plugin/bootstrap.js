let chromeHandle;

function install() {}

async function startup({ resourceURI, rootURI }) {
  await Zotero.initializationPromise;
  rootURI = rootURI || resourceURI.spec;
  if (!rootURI.endsWith("/")) rootURI += "/";
  const startup = Components.classes[
    "@mozilla.org/addons/addon-manager-startup;1"
  ].getService(Components.interfaces.amIAddonManagerStartup);
  chromeHandle = startup.registerChrome(
    Services.io.newURI(rootURI + "manifest.json"),
    [
      ["content", "bilingual-pdf", rootURI + "chrome/content/"]
    ]
  );
  const context = { rootURI };
  context._globalThis = context;
  Services.scriptloader.loadSubScript(
    rootURI + "chrome/content/scripts/bilingual-pdf.js",
    context
  );
  await Zotero.BilingualPDF.hooks.onStartup();
}

async function onMainWindowLoad({ window }) {
  await Zotero.BilingualPDF?.hooks.onMainWindowLoad(window);
}

async function onMainWindowUnload({ window }) {
  await Zotero.BilingualPDF?.hooks.onMainWindowUnload(window);
}

function shutdown(_data, reason) {
  if (reason === APP_SHUTDOWN) return;
  Zotero.BilingualPDF?.hooks.onShutdown();
  if (chromeHandle) {
    chromeHandle.destruct();
    chromeHandle = null;
  }
}

function uninstall() {}
