import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { StatTile } from "../components/Charts";
import { api } from "../lib/api";
import { Inbox } from "../pages/Inbox";

vi.mock("../lib/api", () => ({
  api: { get: vi.fn().mockResolvedValue([]), post: vi.fn(), patch: vi.fn() },
}));

describe("StatTile links", () => {
  it("links to the records behind the number", () => {
    render(
      <MemoryRouter>
        <StatTile label="Resolved by AI" value="60%" to="/inbox?filter=escalated" />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link")).toHaveAttribute("href", "/inbox?filter=escalated");
  });

  it("opens external pages in a new tab", () => {
    render(<StatTile label="LangSmith tracing" value="On" href="https://smith.langchain.com" />);
    const link = screen.getByRole("link");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noreferrer");
  });

  it("stays a plain tile without a destination", () => {
    render(<StatTile label="Tokens used" value="7,941" />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});

describe("Inbox filter from the URL", () => {
  it("applies ?filter= so dashboard tiles can deep-link", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/inbox?filter=negative"]}>
          <Routes>
            <Route path="/inbox" element={<Inbox />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/conversations?feedback=negative"));
    expect(screen.getByRole("button", { name: "Rated unhelpful" })).toHaveClass("active");
  });

  it("ignores unknown filter values", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/inbox?filter=bogus"]}>
          <Routes>
            <Route path="/inbox" element={<Inbox />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/conversations"));
    expect(screen.getByRole("button", { name: "All" })).toHaveClass("active");
  });
});
