// ESLint 9 flat config (TRD 04 FE-202; CIC-017). Same rule set as the former .eslintrc.json:
// Next.js core web vitals, typescript-eslint recommended, jsx-a11y strict, Prettier last.
import { defineConfig, globalIgnores } from "eslint/config";
import nextCoreWebVitals from "eslint-config-next/core-web-vitals";
import jsxA11y from "eslint-plugin-jsx-a11y";
import prettier from "eslint-config-prettier/flat";
import tseslint from "typescript-eslint";

export default defineConfig([
  globalIgnores([
    ".next/",
    "out/",
    "coverage/",
    "playwright-report/",
    "test-results/",
    "next-env.d.ts",
  ]),
  ...nextCoreWebVitals,
  ...tseslint.configs.recommended,
  { rules: jsxA11y.flatConfigs.strict.rules },
  prettier,
  {
    rules: {
      "react/no-danger": "error",
      "no-console": ["error", { allow: ["warn", "error"] }],
      "@typescript-eslint/no-explicit-any": "error",
    },
  },
]);
