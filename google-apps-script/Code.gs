/**
 * Student Management System - private Google Drive bridge.
 * Configure DRIVE_ROOT_FOLDER_ID and API_SECRET in Script Properties.
 * Deploy as a Web App executing as the owner.
 */
function doPost(e) {
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || "{}");
    const props = PropertiesService.getScriptProperties();
    const expected = props.getProperty("API_SECRET") || "";
    if (!expected || !body.secret || !constantTimeEquals_(String(body.secret), expected)) {
      return json_({ ok: false, error: "Unauthorized" });
    }
    const rootId = props.getProperty("DRIVE_ROOT_FOLDER_ID") || "";
    if (!rootId) return json_({ ok: false, error: "Drive root folder is not configured" });
    if (body.action === "upload") return json_(upload_(rootId, body));
    if (body.action === "download") return json_(download_(rootId, body));
    return json_({ ok: false, error: "Unsupported action" });
  } catch (err) {
    console.error(err);
    return json_({ ok: false, error: String(err && err.message ? err.message : err) });
  }
}

function upload_(rootId, body) {
  const folderName = safeName_(body.candidate_folder);
  const filename = safeName_(body.filename);
  if (!folderName || !filename || !body.data_base64) return { ok: false, error: "Missing folder, filename or file data" };
  const root = DriveApp.getFolderById(rootId);
  const folders = root.getFoldersByName(folderName);
  const folder = folders.hasNext() ? folders.next() : root.createFolder(folderName);
  const oldFiles = folder.getFilesByName(filename);
  while (oldFiles.hasNext()) oldFiles.next().setTrashed(true);
  const bytes = Utilities.base64Decode(body.data_base64);
  const blob = Utilities.newBlob(bytes, body.mime_type || "application/octet-stream", filename);
  const file = folder.createFile(blob);
  return { ok: true, file_id: file.getId(), folder_id: folder.getId(), filename: filename };
}

function download_(rootId, body) {
  const fileId = String(body.file_id || "");
  if (!fileId) return { ok: false, error: "Missing file ID" };
  const file = DriveApp.getFileById(fileId);
  const parents = file.getParents();
  let belongsToRoot = false;
  while (parents.hasNext()) {
    const parent = parents.next();
    const grandparents = parent.getParents();
    while (grandparents.hasNext()) if (grandparents.next().getId() === rootId) belongsToRoot = true;
  }
  if (!belongsToRoot) return { ok: false, error: "File is outside the configured Drive folder" };
  return { ok: true, file_id: file.getId(), data_base64: Utilities.base64Encode(file.getBlob().getBytes()) };
}

function safeName_(value) {
  return String(value || "").replace(/[\\/:*?"<>|]/g, "_").trim().substring(0, 150);
}

function constantTimeEquals_(a, b) {
  if (a.length !== b.length) return false;
  let result = 0;
  for (let i = 0; i < a.length; i++) result |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return result === 0;
}

function json_(value) {
  return ContentService.createTextOutput(JSON.stringify(value)).setMimeType(ContentService.MimeType.JSON);
}
