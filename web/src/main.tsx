import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles.css";

class AppBoundary extends React.Component<React.PropsWithChildren, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed ? <main style={{padding: "32px", fontFamily: "sans-serif"}}><h1>页面加载异常</h1><p>请重新加载；若仍失败，可重新登录。账户数据保存在服务器。</p><button onClick={() => window.location.reload()}>重新加载</button><button onClick={() => { localStorage.removeItem("aquant_token"); localStorage.removeItem("aquant_account"); window.location.reload(); }}>重新登录</button></main> : this.props.children;
  }
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <AppBoundary><App /></AppBoundary>
  </React.StrictMode>
);
