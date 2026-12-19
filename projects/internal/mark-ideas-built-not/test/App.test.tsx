import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { App } from "../src/App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("App", () => {
  it("renders the title", () => {
    render(<App />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("mark-ideas-built-not");
  });

  it("shows the greeting returned by the API", async () => {
    const fetchMock = vi.fn(async () => Response.json({ message: "Hello, Ada!" }));
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ada" } });
    fireEvent.click(screen.getByRole("button", { name: "Say hello" }));

    expect((await screen.findByRole("status")).textContent).toBe("Hello, Ada!");
    expect(fetchMock).toHaveBeenCalledWith("/api/greeting?name=Ada", expect.anything());
  });

  it("shows an error when the API fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("boom", { status: 500 })));

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Say hello" }));

    expect((await screen.findByRole("alert")).textContent).toContain("500");
  });
});
