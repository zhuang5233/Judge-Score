import path from "node:path";
import {homedir} from "node:os";
import * as fs from "node:fs/promises";
import {constants} from "node:fs";
import {execFile} from "node:child_process";
import {promisify} from "node:util";
import {randomUUID} from "node:crypto";

const run = promisify(execFile);
const preference = ".clip-directory";

export async function selectedFolder(folder) {
  try { return await fs.readFile(path.join(folder, preference), "utf8"); }
  catch (e) { if (e.code === "ENOENT") return folder; throw e; }
}

export async function chooseFolder() {
  try {
    const {stdout} = await run("/usr/bin/osascript", ["-e", 'POSIX path of (choose folder with prompt "选择本场运动员录像保存文件夹")']);
    return stdout.trimEnd();
  } catch (e) {
    if (e.stderr?.includes("(-128)")) return null;
    throw Error("无法打开文件夹选择器，请回到计分主机桌面重试");
  }
}

export async function setFolder(folder, selected) {
  if (typeof selected !== "string" || !selected.trim() || selected.includes("\0"))
    throw Error("请输入已有文件夹的完整路径");
  const input = selected.startsWith("~/") ? path.join(homedir(), selected.slice(2)) : selected;
  if (!path.isAbsolute(input)) throw Error("请输入绝对路径，或以 ~/ 开头的路径");
  let destination;
  try {
    destination = await fs.realpath(input);
    if (!(await fs.stat(destination)).isDirectory()) throw Error("请选择文件夹");
    await fs.access(destination, constants.W_OK | constants.X_OK);
  } catch (error) {
    if (["ENOENT", "ENOTDIR"].includes(error.code)) throw Error("找不到该文件夹，请核对路径或连接外置盘");
    if (["EACCES", "EPERM", "EROFS"].includes(error.code)) throw Error("该文件夹不可写，请选择其他位置");
    throw error;
  }
  await fs.mkdir(folder, {recursive:true});
  const temp = path.join(folder, preference + "." + randomUUID());
  try {
    await fs.writeFile(temp, destination, {mode:0o600, flag:"wx"});
    await fs.rename(temp, path.join(folder, preference));
  } finally {
    await fs.rm(temp, {force:true});
  }
  return destination;
}

export function clipName(meta, created) {
  const label = (meta.fileLabel || meta.label).normalize("NFC")
    .replace(/[\\/:*?"<>|\x00-\x1f\x7f]/g, "-").replace(/\s*·\s*/g, "_").replace(/^\.+|[. ]+$/g, "");
  let stem = "";
  for (const ch of label) {
    if (Buffer.byteLength(stem + ch) > 182) break;
    stem += ch;
  }
  const d = new Date(created);
  const pad = v => String(v).padStart(2,"0");
  const date = [d.getFullYear(),pad(d.getMonth()+1),pad(d.getDate())].join("");
  const time = [d.getHours(),d.getMinutes(),d.getSeconds()].map(pad).join("");
  return (stem || "本跳") + "_" + date + "-" + time + ".mp4";
}

export async function copyNamed(file, folder, name) {
  for (let index=1; ; index++) {
    const candidate = index === 1 ? name : name.slice(0,-4) + " (" + index + ").mp4";
    try {
      await fs.copyFile(file, path.join(folder,candidate), constants.COPYFILE_EXCL | constants.COPYFILE_FICLONE);
      return candidate;
    } catch (e) { if (e.code !== "EEXIST") throw e; }
  }
}
