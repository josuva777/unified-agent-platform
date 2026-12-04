import { readFile, writeFile } from "node:fs/promises";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const projectRoot = dirname(fileURLToPath(import.meta.url));
const builtIndex = resolve(projectRoot, "../src/uap/studio/dist/index.html");

export default defineConfig({
  base: "./",
  plugins: [
    react(),
    {
      name: "normalize-built-html-line-endings",
      closeBundle: async () => {
        const html = await readFile(builtIndex, "utf8");
        await writeFile(builtIndex, html.replace(/\r\n?/g, "\n"), "utf8");
      },
    },
  ],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8420",
      "/.well-known": "http://127.0.0.1:8420",
    },
  },
  build: {
    outDir: resolve(projectRoot, "../src/uap/studio/dist"),
    emptyOutDir: true,
  },
});
