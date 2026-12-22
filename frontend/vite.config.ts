import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import stylex from "@stylexjs/unplugin";
import { viteSingleFile } from "vite-plugin-singlefile";

const here = path.dirname(fileURLToPath(import.meta.url));
const tokensPath = path.resolve(here, "../packages/astryx-ui/src/tokens.stylex.ts");
const distDir = path.resolve(here, "dist");

function inlineExtraStylexAsset(): Plugin {
  return {
    name: "astryx-inline-stylex-css",
    enforce: "post",
    closeBundle(): void {
      const htmlPath = path.join(distDir, "index.html");
      const stylexCssPath = path.join(distDir, "assets", "stylex.css");
      if (!fs.existsSync(htmlPath) || !fs.existsSync(stylexCssPath)) {
        return;
      }
      const css = fs.readFileSync(stylexCssPath, "utf-8");
      const html = fs.readFileSync(htmlPath, "utf-8");
      if (css.trim() && !html.includes(css)) {
        fs.writeFileSync(htmlPath, html.replace("</head>", `<style>${css}</style></head>`), "utf-8");
      }
      fs.rmSync(stylexCssPath, { force: true });
    },
  };
}

export default defineConfig({
  plugins: [
    stylex.vite({
      useCSSLayers: false,
      aliases: {
        "@dontkwo/astryx-ui/tokens.stylex": [tokensPath],
      },
    }),
    react(),
    viteSingleFile(),
    inlineExtraStylexAsset(),
  ],
  base: "./",
  optimizeDeps: {
    exclude: ["@dontkwo/astryx-ui"],
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    assetsInlineLimit: 100000000,
  },
});
