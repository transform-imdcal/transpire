import { apiUrl, csrfToken } from "@/lib/api";

/** A signed upload from the API: "s3" posts the form fields and file to the bucket; "api" puts the file to the API (development). */
export type UploadForm = { target: "s3" | "api"; url: string; fields: Record<string, string> };

/** Upload with progress. S3 gets the signed form (no cookies); local development posts to the API. */
export function sendUpload(file: File, upload: UploadForm, onProgress: (fraction: number) => void) {
  return new Promise<void>((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.upload.onprogress = (event) => { if (event.lengthComputable) onProgress(event.loaded / event.total); };
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) return resolve();
      let detail = "";
      try { detail = (JSON.parse(request.responseText) as { detail?: string }).detail ?? ""; } catch { /* S3 answers in XML */ }
      reject(new Error(detail || (request.status === 403 ? "The upload link expired. Try again." : "The upload didn't go through. Try again.")));
    };
    request.onerror = () => reject(new Error("The upload was interrupted. Check your connection and try again."));
    if (upload.target === "s3") {
      const form = new FormData();
      for (const [name, value] of Object.entries(upload.fields)) form.append(name, value);
      form.append("file", file);
      request.open("POST", upload.url);
      request.send(form);
    } else {
      request.open("PUT", apiUrl(upload.url));
      request.withCredentials = true;
      request.setRequestHeader("Content-Type", file.type || "application/octet-stream");
      const token = csrfToken();
      if (token) request.setRequestHeader("X-CSRF-Token", token);
      request.send(file);
    }
  });
}
