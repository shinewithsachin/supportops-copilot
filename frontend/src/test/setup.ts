import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

// With `globals: false`, Testing Library can't register its automatic cleanup, so unmount
// every rendered tree here; otherwise elements from one test leak into the next.
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});
