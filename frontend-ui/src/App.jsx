import React from "react";
import VoicePage from "./pages/VoicePage";
import NoiseMonitorPage from "./pages/NoiseMonitorPage";
import "./App.css";

function App() {
  const path = window.location.pathname.replace(/\/+$/, "") || "/";
  return (
    <div className="app">
      {path === "/noise" ? <NoiseMonitorPage /> : <VoicePage />}
    </div>
  );
}

export default App;
