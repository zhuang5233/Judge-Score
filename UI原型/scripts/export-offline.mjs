import { readFile, writeFile } from "node:fs/promises";
const root = new URL("../dist/client/", import.meta.url);
const html = await readFile(new URL("index.html", root), "utf8");
const script = html.match(/<script[^>]+src="([^"]+)"[^>]*><\/script>/);
const style = html.match(/<link[^>]+href="([^"]+\.css)"[^>]*>/);
if (!script || !style) throw new Error("离线导出需要一个入口脚本和一个样式表");
const localAsset = (path) => new URL(path.replace(/^\//, ""), root);
const js = await readFile(localAsset(script[1]), "utf8");
const css = await readFile(localAsset(style[1]), "utf8");
const output = html
  .replace(script[0], "")
  .replace(style[0], () => "<style>" + css + "</style>")
  .replace(
    "</body>",
    () =>
      "<script>" + js.replace(/<\/script/gi, "<\\/script") + "</script></body>",
  );
await writeFile(new URL("../打开界面原型.html", import.meta.url), output);
