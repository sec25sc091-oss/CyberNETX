import React from "react";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";
import App from "./App";

beforeEach(() => {
  global.fetch = jest.fn(() =>
    Promise.resolve({
      ok: true,
      json: () =>
        Promise.resolve({
          nodes: [],
          edges: [],
          alerts: [],
          results: [],
          datasets: [],
          holders: [],
        }),
    })
  );
  HTMLCanvasElement.prototype.getContext = jest.fn(() => ({
    clearRect: jest.fn(),
    beginPath: jest.fn(),
    moveTo: jest.fn(),
    lineTo: jest.fn(),
    stroke: jest.fn(),
    arc: jest.fn(),
    fill: jest.fn(),
    fillText: jest.fn(),
    save: jest.fn(),
    restore: jest.fn(),
    translate: jest.fn(),
    scale: jest.fn(),
  }));
});

test("renders core WCAG 2.1 AA landmarks, single h1, and labeled controls", async () => {
  const { container } = render(<App />);

  expect(container.querySelector("header")).toBeInTheDocument();
  expect(screen.getByRole("navigation", { name: /primary navigation/i })).toBeInTheDocument();
  expect(container.querySelector("footer")).toBeInTheDocument();

  const headings = container.querySelectorAll("h1");
  expect(headings.length).toBe(1);
  expect(headings[0]).toHaveTextContent(/TraceNetX/i);

  const activeTab = screen.getByRole("button", { current: "page" });
  expect(activeTab).toBeInTheDocument();

  const controls = container.querySelectorAll("input, select, textarea");
  controls.forEach((el) => {
    const hasAria = el.hasAttribute("aria-label") || el.hasAttribute("aria-labelledby");
    const hasLabel = el.id && container.querySelector(`label[for="${el.id}"]`);
    expect(hasAria || Boolean(hasLabel)).toBe(true);
  });

  // Verify every button has an accessible name and no clickable non-interactive divs exist
  const buttons = container.querySelectorAll("button");
  buttons.forEach((btn) => {
    const name = (btn.getAttribute("aria-label") || btn.textContent || "").trim();
    expect(name.length).toBeGreaterThan(0);
  });
  const clickableDivs = Array.from(container.querySelectorAll("div[onclick], span[onclick]"));
  expect(clickableDivs.length).toBe(0);
});
