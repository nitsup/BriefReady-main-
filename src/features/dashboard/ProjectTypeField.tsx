import { FormField, inputStyles } from "../../components/ui/FormField";
import {
  projectTypeGroups,
  type ProjectType,
} from "../../types/project";

interface ProjectTypeFieldProps {
  projectType: ProjectType | "";
  customProjectType: string;
  disabled?: boolean;
  onProjectTypeChange: (value: ProjectType | "") => void;
  onCustomProjectTypeChange: (value: string) => void;
}

export function ProjectTypeField({
  projectType,
  customProjectType,
  disabled = false,
  onProjectTypeChange,
  onCustomProjectTypeChange,
}: ProjectTypeFieldProps) {
  return (
    <>
      <FormField
        hint="Choose the closest fit. You can refine the scope during discovery."
        id="project-type"
        label="Project type"
        required
      >
        <select
          aria-describedby="project-type-hint"
          className={`${inputStyles} cursor-pointer`}
          disabled={disabled}
          id="project-type"
          onChange={(event) =>
            onProjectTypeChange(event.currentTarget.value as ProjectType | "")
          }
          required
          value={projectType}
        >
          <option value="">Select a project type</option>
          {projectTypeGroups.map((group) => (
            <optgroup key={group.label} label={group.label}>
              {group.types.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </FormField>
      {projectType === "other" && (
        <FormField
          id="custom-project-type"
          label="Custom project type"
          required
        >
          <input
            className={inputStyles}
            id="custom-project-type"
            maxLength={120}
            onChange={(event) =>
              onCustomProjectTypeChange(event.currentTarget.value)
            }
            required
            value={customProjectType}
          />
        </FormField>
      )}
    </>
  );
}
