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
      // New in eslint-config-next 16 (eslint-plugin-react-hooks 7, React Compiler rules); not part of
      // the Next 15 rule set. They flag deliberate patterns: reading sessionStorage or the stored
      // token after mount (BackLink, AuthProvider), timer state (AlertReviewForm) and the current
      // time while rendering (AdminPanel). Reviewing those is a separate change, not this upgrade.
      "react-hooks/set-state-in-effect": "off",
      "react-hooks/purity": "off",
    },
  },
]);
