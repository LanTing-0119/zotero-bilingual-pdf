export type JobStatus =
  | "queued"
  | "uploading"
  | "ocr"
  | "translating"
  | "rendering"
  | "completed"
  | "imported"
  | "failed"
  | "cancelled";

export interface Job {
  id: string;
  source_path: string;
  output_path: string | null;
  zotero_attachment_id: number;
  zotero_parent_id: number;
  title: string;
  status: JobStatus;
  stage_progress: number;
  overall_progress: number;
  error: string | null;
}

export interface JobInput {
  source_path: string;
  zotero_attachment_id: number;
  zotero_parent_id: number;
  title: string;
}

export class ServiceAPI {
  constructor(private readonly baseURL: string) {}

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const response = await Zotero.HTTP.request(
      init.method || "GET",
      this.baseURL + path,
      {
        body: init.body ? String(init.body) : undefined,
        headers: {
          "Content-Type": "application/json",
        },
        responseType: "json",
        timeout: 10000,
      },
    );
    const payload = response.response;
    if (response.status < 200 || response.status >= 300) {
      throw new Error(
        payload?.detail || `Local service HTTP ${response.status}`,
      );
    }
    return payload as T;
  }

  health(): Promise<any> {
    return this.request("/health");
  }

  listJobs(): Promise<Job[]> {
    return this.request("/jobs");
  }

  createJobs(items: JobInput[]): Promise<{ jobs: Job[]; skipped_attachment_ids: number[] }> {
    return this.request("/jobs", {
      method: "POST",
      body: JSON.stringify({ items }),
    });
  }

  cancel(jobID: string): Promise<Job> {
    return this.request(`/jobs/${jobID}`, { method: "DELETE" });
  }

  deleteJob(jobID: string): Promise<void> {
    return this.request(`/jobs/${jobID}/record`, { method: "DELETE" });
  }

  clearFailed(): Promise<{ deleted: number }> {
    return this.request("/jobs", { method: "DELETE" });
  }

  retry(jobID: string): Promise<Job> {
    return this.request(`/jobs/${jobID}/retry`, { method: "POST" });
  }

  markImported(jobID: string): Promise<Job> {
    return this.request(`/jobs/${jobID}/imported`, { method: "POST" });
  }

  getConfig(): Promise<any> {
    return this.request("/config");
  }

  updateConfig(config: Record<string, unknown>): Promise<any> {
    return this.request("/config", {
      method: "PUT",
      body: JSON.stringify(config),
    });
  }
}
