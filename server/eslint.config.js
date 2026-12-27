import js from "@eslint/js";
import globals from "globals";

const rules = { eqeqeq: "error", "no-var": "error", "prefer-const": "error", "no-unused-vars": ["error", { varsIgnorePattern: "^_" }] };

export default [
  { ignores: ["node_modules/", "data/"] },
  js.configs.recommended,
  { files: ["src/**", "test/**", "*.js"], languageOptions: { globals: globals.node }, rules },
  { files: ["public/**"], languageOptions: { globals: globals.browser }, rules },
];
