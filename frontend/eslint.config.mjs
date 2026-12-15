import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTypescript from "eslint-config-next/typescript";

export default defineConfig([
  ...nextVitals,
  ...nextTypescript,
  globalIgnores([".next/**", "out/**", "build/**", "next-env.d.ts"]),
  {
    // Dashboard views start async API reads in effects and reset controlled forms when opened.
    files: ["components/dashboard-shell.tsx", "components/views/**/*.tsx"],
    rules: { "react-hooks/set-state-in-effect": "off" },
  },
]);
