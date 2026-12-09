import { describe, expect, it } from "vitest";
import { projectTypeGroups, projectTypes, projectTypeLabel } from "./project";

describe("project type options", () => {
  it("exposes the 24 selectable project types with custom type support", () => {
    expect(projectTypes).toHaveLength(24);
    expect(new Set(projectTypes).size).toBe(24);
    expect(projectTypes).toContain("other");
    expect(
      projectTypeGroups.reduce((count, group) => count + group.types.length, 0),
    ).toBe(24);
    expect(projectTypeLabel("other")).toBe("Other / custom");
  });
});
