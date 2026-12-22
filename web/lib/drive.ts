const driveApi = "https://www.googleapis.com/drive/v3";
const uploadApi = "https://www.googleapis.com/upload/drive/v3";
let cached: { token: string; expires: number } | undefined;

async function accessToken() {
  if (cached && cached.expires > Date.now() + 60_000) return cached.token;
  const { GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_DRIVE_REFRESH_TOKEN } = process.env;
  if (!GOOGLE_CLIENT_ID || !GOOGLE_CLIENT_SECRET || !GOOGLE_DRIVE_REFRESH_TOKEN) {
    throw new Error("Google Drive OAuth credentials are not configured");
  }
  const response = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      client_id: GOOGLE_CLIENT_ID,
      client_secret: GOOGLE_CLIENT_SECRET,
      refresh_token: GOOGLE_DRIVE_REFRESH_TOKEN,
      grant_type: "refresh_token",
    }),
    cache: "no-store",
  });
  const data = await response.json();
  if (!response.ok || typeof data.access_token !== "string") {
    throw new Error(`Google token refresh failed (${response.status})`);
  }
  cached = { token: data.access_token, expires: Date.now() + Number(data.expires_in || 3600) * 1000 };
  return cached.token;
}

async function driveFetch(path: string, init: RequestInit = {}) {
  const token = await accessToken();
  const response = await fetch(`${driveApi}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, ...init.headers },
    cache: "no-store",
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`Google Drive API ${response.status}: ${body.slice(0, 400)}`);
  }
  return response;
}

function escapeQuery(value: string) {
  return value.replace(/\\/g, "\\\\").replace(/'/g, "\\'");
}

export async function listFiles(parentId: string, folders?: boolean) {
  const all: DriveFile[] = [];
  let pageToken = "";
  do {
    const params = new URLSearchParams({
      q: `'${escapeQuery(parentId)}' in parents and trashed = false${folders === undefined ? "" : folders ? " and mimeType = 'application/vnd.google-apps.folder'" : " and mimeType != 'application/vnd.google-apps.folder'"}`,
      fields: "nextPageToken,files(id,name,mimeType,modifiedTime,size,md5Checksum,webViewLink)",
      pageSize: "1000",
      orderBy: "name",
    });
    if (pageToken) params.set("pageToken", pageToken);
    const data = await (await driveFetch(`/files?${params}`)).json();
    all.push(...(data.files || []));
    pageToken = data.nextPageToken || "";
  } while (pageToken);
  return all;
}

export interface DriveFile {
  id: string;
  name: string;
  mimeType?: string;
  modifiedTime?: string;
  size?: string;
  md5Checksum?: string;
  parents?: string[];
  trashed?: boolean;
  webViewLink?: string;
}

export async function findFolder(name: string, parentId?: string) {
  const parent = parentId ? `'${escapeQuery(parentId)}' in parents` : "'root' in parents";
  const q = `name = '${escapeQuery(name)}' and mimeType = 'application/vnd.google-apps.folder' and ${parent} and trashed = false`;
  const data = await (await driveFetch(`/files?${new URLSearchParams({ q, fields: "files(id,name)", pageSize: "100" })}`)).json();
  return (data.files || [])[0] as DriveFile | undefined;
}

export async function ensureFolder(name: string, parentId: string) {
  const existing = await findFolder(name, parentId);
  if (existing) return existing.id;
  const response = await driveFetch("/files?fields=id", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, mimeType: "application/vnd.google-apps.folder", parents: [parentId] }),
  });
  return (await response.json()).id as string;
}

export async function folioCaseRoot() {
  const configured = process.env.FOLIOCASE_DRIVE_ROOT_ID?.trim();
  if (configured) {
    if (!/^[\w-]{10,}$/.test(configured)) throw new Error("Invalid FOLIOCASE_DRIVE_ROOT_ID");
    const root = await fileMetadata(configured);
    if (root.trashed || root.mimeType !== "application/vnd.google-apps.folder") throw new Error("Configured Drive root is not an available folder");
    return configured;
  }
  const folder = await findFolder("FolioCase");
  if (!folder?.id) throw new Error("Google Drive folder FolioCase was not found");
  return folder.id;
}

export async function getJson(fileId: string) {
  const response = await driveFetch(`/files/${encodeURIComponent(fileId)}?alt=media`);
  return response.json();
}

export async function getNamedJson(parentId: string, name: string) {
  const files = await listFiles(parentId, false);
  const file = files.find((item) => item.name === name);
  if (!file) return null;
  return { id: file.id, data: await getJson(file.id) };
}

export async function putFile(parentId: string, name: string, content: string | Buffer, mimeType: string, existingId?: string) {
  const existing = existingId ? { id: existingId } : (await listFiles(parentId, false)).find((item) => item.name === name);
  const boundary = `foliocase_${crypto.randomUUID()}`;
  const metadata = JSON.stringify({ name, mimeType, ...(existing ? {} : { parents: [parentId] }) });
  const raw = Buffer.isBuffer(content) ? content : Buffer.from(content);
  const body = Buffer.concat([
    Buffer.from(`--${boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${metadata}\r\n--${boundary}\r\nContent-Type: ${mimeType}\r\n\r\n`),
    raw,
    Buffer.from(`\r\n--${boundary}--`),
  ]);
  const method = existing ? "PATCH" : "POST";
  const url = `${uploadApi}/files${existing ? `/${encodeURIComponent(existing.id)}` : ""}?uploadType=multipart&fields=id,name`;
  const token = await accessToken();
  const response = await fetch(url, {
    method,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": `multipart/related; boundary=${boundary}` },
    body,
    cache: "no-store",
  });
  if (!response.ok) throw new Error(`Google Drive upload failed (${response.status})`);
  return response.json();
}

export async function copyReviewFile(source: DriveFile, folder: string): Promise<DriveFile> {
  const response = await driveFetch(`/files/${encodeURIComponent(source.id)}/copy?fields=id,name,md5Checksum&supportsAllDrives=true`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: source.name, parents: [folder] }),
  });
  return response.json();
}

export async function fileMetadata(fileId: string): Promise<DriveFile> {
  return (await driveFetch(`/files/${encodeURIComponent(fileId)}?fields=id,name,mimeType,size,parents,trashed`)).json();
}

export async function downloadFile(fileId: string, range?: { start: number; end: number }) {
  const response = await driveFetch(`/files/${encodeURIComponent(fileId)}?alt=media`, range ? {
    headers: { Range: `bytes=${range.start}-${range.end}` },
  } : {});
  if (range && response.status !== 206) throw new Error("Google Drive did not honor the media byte range");
  return { body: Buffer.from(await response.arrayBuffer()), type: response.headers.get("content-type") || "application/octet-stream" };
}

export async function renameFile(fileId: string, name: string) {
  const response = await driveFetch(`/files/${encodeURIComponent(fileId)}?fields=id,name`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }),
  });
  return response.json() as Promise<DriveFile>;
}
