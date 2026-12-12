import { loadEvents } from "./eventStorage";
import React from "react";
import { createRoot } from "react-dom/client";
import { ReplayViewer } from "./Replay";
import {Recorder} from "./HostReplay";
import { App } from "./App.jsx";
import "./styles.css";
import "./competition.css";
import "../../计分主机/competition/static/competition/fis-theme.css";

const root = createRoot(document.getElementById("root"));
const viewingEvent = new URLSearchParams(location.search).get("replayView");
if (viewingEvent) root.render(<ReplayViewer event={viewingEvent} />);
else if (new URLSearchParams(location.search).has("hostAttempt")) root.render(<Recorder meta={Object.fromEntries(new URLSearchParams(location.search))}/>);
else
  loadEvents()
    .then((initialState) =>
      root.render(
        <React.StrictMode>
          <App initialState={initialState} />
        </React.StrictMode>,
      ),
    )
    .catch(() =>
      root.render(
        <main>
          <h1>暂时无法读取本地赛事库</h1>
          <p>请重新打开此页并检查浏览器存储权限。已有赛事文件保留在原位置。</p>
        </main>,
      ),
    );
