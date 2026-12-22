import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App.jsx";
import { AuthProvider } from "./auth.jsx";

// apply the saved theme before the first paint (no light flash in dark mode)
document.documentElement.dataset.theme = localStorage.getItem("ep_theme") || "light";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <AuthProvider>
      <App />
    </AuthProvider>
  </StrictMode>
);