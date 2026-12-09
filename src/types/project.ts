export const projectTypeGroups = [
  {
    label: "Technology",
    types: [
      ["software_development", "Software development"],
      ["website_development", "Website development"],
      ["mobile_applications", "Mobile applications"],
      ["ai_ml", "AI / machine learning"],
      ["data_science", "Data science"],
      ["game_development", "Game development"],
      ["automation_robotics", "Automation / robotics"],
      ["hardware_engineering", "Hardware engineering"],
    ],
  },
  {
    label: "Research and learning",
    types: [
      ["scientific_research", "Scientific research"],
      ["academic_study", "Academic study"],
      ["education_teaching", "Education / teaching"],
    ],
  },
  {
    label: "Business and creative",
    types: [
      ["business_startup", "Business / startup"],
      ["marketing", "Marketing"],
      ["content_creation", "Content creation"],
      ["graphic_design", "Graphic design"],
      ["ui_ux_design", "UI / UX design"],
      ["product_development", "Product development"],
      ["event_planning", "Event planning"],
      ["writing_publishing", "Writing / publishing"],
    ],
  },
  {
    label: "Personal and community",
    types: [
      ["career_development", "Career development"],
      ["personal_goals", "Personal goals"],
      ["finance_budget_planning", "Finance / budget planning"],
      ["community_projects", "Community projects"],
    ],
  },
  {
    label: "Other",
    types: [["other", "Other / custom"]],
  },
] as const;

export type ProjectType = (typeof projectTypeGroups)[number]["types"][number][0];

export const projectTypes = projectTypeGroups.flatMap((group) =>
  group.types.map(([value]) => value),
) as ProjectType[];

export function isProjectType(value: unknown): value is ProjectType {
  return typeof value === "string" && projectTypes.includes(value as ProjectType);
}

export function projectTypeLabel(value: ProjectType | null | undefined): string {
  if (!value) {
    return "";
  }
  for (const group of projectTypeGroups) {
    const option = group.types.find(([slug]) => slug === value);
    if (option) {
      return option[1];
    }
  }
  return value;
}
