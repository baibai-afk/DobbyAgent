import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    environment: "node",
    include: ["src/**/*.test.ts"],
    // The default "threads" pool shares a module-runner cache directory that is
    // not always writable in this environment (EPERM on temp writes), which
    // silently dropped test files from the run — you would see "15 passed"
    // instead of 16. Isolated forks plus serial file execution collect every
    // file reliably.
    pool: "forks",
    fileParallelism: false,
  },
});
