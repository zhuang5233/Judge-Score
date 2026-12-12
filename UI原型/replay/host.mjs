import {closeLiveRelay} from "./local-live.mjs";
import http from "node:http";
import {readFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import path from "node:path";
import {replayService} from "./service.mjs";
const root=fileURLToPath(new URL("../dist/client/",import.meta.url));
let middleware;
const server=http.createServer((req,res)=>middleware(req,res,async()=>{
  const route=new URL(req.url,"http://localhost").pathname;
  if(req.method!=="GET" || !(route==="/" || route==="/replay-view/" || /^\/assets\/[a-zA-Z0-9._-]+\.(js|css)$/.test(route))){res.writeHead(404);return res.end();}
  const file=route.startsWith("/assets/")?route.slice(1):"index.html";
  try{
    const content=await readFile(path.join(root,file));
    res.writeHead(200,{"Content-Type":file.endsWith(".js")?"text/javascript":file.endsWith(".css")?"text/css":"text/html; charset=utf-8"});
    res.end(content);
  }catch{res.writeHead(404);res.end();}
}));
replayService({directory:process.env.AE_VIDEO_PATH}).configureServer({httpServer:server,middlewares:{use(fn){middleware=fn;}}});
server.listen(8475,"127.0.0.1");

for(const signal of ["SIGINT","SIGTERM"])process.once(signal,()=>{closeLiveRelay();process.exit(0)});
