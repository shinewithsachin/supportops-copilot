import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DailyColumns, HBarList } from "../components/Charts";
import { StatusBadge } from "../components/StatusBadge";
import { formatPercent, formatRupees } from "../lib/format";

describe("StatusBadge", () => {
  it("always shows a text label next to the colour", () => {
    render(<StatusBadge status="pending_review" />);
    expect(screen.getByText("Pending review")).toBeInTheDocument();
  });

  it("falls back to the raw status", () => {
    render(<StatusBadge status="mystery" />);
    expect(screen.getByText("mystery")).toBeInTheDocument();
  });
});

describe("charts", () => {
  it("labels the latest column and offers a table view", () => {
    render(
      <DailyColumns
        label="Customer messages per day"
        data={[
          { day: "2026-11-24", value: 3 },
          { day: "2026-11-25", value: 7 },
        ]}
      />,
    );
    expect(screen.getByRole("img", { name: "Customer messages per day" })).toBeInTheDocument();
    expect(screen.getByText("7")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show table" })).toBeInTheDocument();
  });

  it("renders an empty state for tool usage", () => {
    render(<HBarList rows={[]} />);
    expect(screen.getByText("No tool calls yet.")).toBeInTheDocument();
  });
});

describe("formatters", () => {
  it("formats rupees and percentages", () => {
    expect(formatRupees("1598.00")).toBe("Rs 1,598");
    expect(formatPercent(0.853)).toBe("85%");
    expect(formatPercent(null)).toBe("No data");
  });
});
