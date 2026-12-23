import { render, screen } from "@testing-library/react";

import HomePage from "./page";

describe("HomePage", () => {
  it("identifies the application and flagship purpose", () => {
    render(<HomePage />);

    expect(screen.getByRole("heading", { name: /food recall response/i })).toBeInTheDocument();
    expect(screen.getByText("RecallRadar India")).toBeInTheDocument();
  });
});
