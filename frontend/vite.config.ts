import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Where `python manage.py runserver` listens.
const BACKEND = "http://127.0.0.1:8080";

// The browser only talks to Vite, which forwards these paths to Django.
// Everything is same-origin, so the backend needs no CORS setup.
const proxy = { "/api": BACKEND, "/media": BACKEND };

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true, proxy },
  preview: { port: 5173, strictPort: true, proxy },
});
