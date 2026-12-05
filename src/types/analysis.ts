export type Preset = "website" | "mobile_app" | "ui_ux_design" | "general";

export interface AnalyzeRequest {
  original_text: string;
  preset: Preset;
}

export interface ConfirmedRequirement {
  detail: string;
  quote: string;
  quote_verified: boolean;
  start_index?: number | null;
  end_index?: number | null;
}

export interface UnclearPhrase {
  phrase: string;
  quote: string;
  reason: string;
  quote_verified: boolean;
  start_index?: number | null;
  end_index?: number | null;
}

export interface ChecklistItem {
  item: string;
  status: "confirmed" | "to_be_confirmed";
  source_quote?: string | null;
}

export interface DraftBrief {
  text: string;
  email_text: string;
  whatsapp_text: string;
}

export interface ClientQuestion {
  priority: number;
  topic: string;
  question: string;
  email_text: string;
  whatsapp_text: string;
}

export interface AnalyzeResponse {
  original_text: string;
  preset: Preset;
  confirmed: ConfirmedRequirement[];
  unclear: UnclearPhrase[];
  missing: string[];
  draft_brief: DraftBrief;
  deliverables_checklist: ChecklistItem[];
  client_questions: ClientQuestion[];
}

export interface ErrorResponse {
  error: string;
  detail: string;
}
