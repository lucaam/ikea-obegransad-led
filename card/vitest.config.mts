import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    root: "card",
    environment: "happy-dom",
    include: ["test/**/*.test.ts"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.ts"],
      reporter: ["text"],
      thresholds: { lines: 100, functions: 100, branches: 100, statements: 100 },
    },
  },
});
