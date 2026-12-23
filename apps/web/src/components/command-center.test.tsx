import { render, screen } from "@testing-library/react";

import { CommandCenter } from "./command-center";

describe("CommandCenter", () => {
  it("does not expose tenant operations without a verified browser session", () => {
    window.sessionStorage.clear();
    render(<CommandCenter />);

    expect(screen.getByRole("heading", { name: /sign in to open the command center/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /go to sign in/i })).toHaveAttribute("href", "/login");
  });
});
