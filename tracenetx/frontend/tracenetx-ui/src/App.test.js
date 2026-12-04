import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";
import App from "./App";

beforeEach(() => {
  global.fetch = jest.fn(() =>
    Promise.resolve({
      ok: true,
      json: () => Promise.resolve({ nodes: [], edges: [], alerts: [], results: [], datasets: [], holders: [] }),
    })
  );
  HTMLCanvasElement.prototype.getContext = jest.fn(() => ({
    clearRect: jest.fn(), beginPath: jest.fn(), moveTo: jest.fn(), lineTo: jest.fn(),
    stroke: jest.fn(), arc: jest.fn(), fill: jest.fn(), fillText: jest.fn(),
    save: jest.fn(), restore: jest.fn(), translate: jest.fn(), scale: jest.fn(),
  }));
});

test("renders TraceNetX heading", () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: /TraceNetX/i })).toBeInTheDocument();
});
