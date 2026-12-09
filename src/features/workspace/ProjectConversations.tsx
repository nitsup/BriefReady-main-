import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { ApiError } from "../../services/api";
import {
  createConversation,
  decideSuggestion,
  getConversation,
  listConversations,
  sendConversationMessage,
  updateConversation,
  type Conversation,
  type ConversationDetail,
  type ConversationSummary,
  type ConversationStatus,
  type DiscoveryState,
} from "../../services/conversations";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { inputStyles } from "../../components/ui/FormField";
import { ProjectPlans } from "./ProjectPlans";

interface ProjectConversationsProps {
  accessToken: string;
  userId: string;
  projectId: string;
}

interface RetryRequest {
  action: "message" | "skip_question";
  content: string;
  requestId: string;
}

export function ProjectConversations({
  accessToken,
  userId,
  projectId,
}: ProjectConversationsProps) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [draft, setDraft] = useState("");
  const [retryRequest, setRetryRequest] = useState<RetryRequest | null>(null);
  const [isLoadingList, setIsLoadingList] = useState(true);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [isCreating, setIsCreating] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadDetail, setReloadDetail] = useState(0);
  const [isRenaming, setIsRenaming] = useState(false);
  const [renameTitle, setRenameTitle] = useState("");
  const [busySuggestionId, setBusySuggestionId] = useState<string | null>(null);
  const selectedIdRef = useRef(selectedId);
  const sendControllerRef = useRef<AbortController | null>(null);

  selectedIdRef.current = selectedId;

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setConversations([]);
    setSelectedId("");
    setDetail(null);
    setActionError(null);
    setLoadError(null);
    setIsLoadingList(true);

    void listConversations(
      accessToken,
      userId,
      projectId,
      controller.signal,
    )
      .then((records) => {
        if (!active) {
          return;
        }
        setConversations(records);
        setSelectedId(records[0]?.id ?? "");
      })
      .catch((error: unknown) => {
        if (active && !isAbortError(error)) {
          setLoadError(errorMessage(error, "Conversations could not be loaded."));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingList(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
      sendControllerRef.current?.abort();
    };
  }, [accessToken, userId, projectId]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      setIsLoadingDetail(false);
      return;
    }

    const controller = new AbortController();
    let active = true;
    setDetail(null);
    setActionError(null);
    setLoadError(null);
    setIsLoadingDetail(true);
    sendControllerRef.current?.abort();
    setIsSending(false);

    void getConversation(
      accessToken,
      userId,
      projectId,
      selectedId,
      controller.signal,
    )
      .then((record) => {
        if (active) {
          setDetail(record);
          setRenameTitle(record.conversation.title);
        }
      })
      .catch((error: unknown) => {
        if (active && !isAbortError(error)) {
          setLoadError(errorMessage(error, "Conversation could not be loaded."));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingDetail(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [accessToken, userId, projectId, selectedId, reloadDetail]);

  async function handleCreateConversation() {
    setIsCreating(true);
    setActionError(null);
    try {
      const created = await createConversation(
        accessToken,
        userId,
        projectId,
      );
      setConversations((current) => [created, ...current]);
      setSelectedId(created.id);
      setDraft("");
      setRetryRequest(null);
    } catch (error) {
      setActionError(errorMessage(error, "Conversation could not be created."));
    } finally {
      setIsCreating(false);
    }
  }

  async function handleSend(
    content: string,
    action: "message" | "skip_question",
  ) {
    const conversation = detail?.conversation;
    if (
      !content ||
      !conversation ||
      conversation.status !== "active" ||
      isSending
    ) {
      return;
    }

    const requestId =
      retryRequest?.content === content && retryRequest.action === action
        ? retryRequest.requestId
        : globalThis.crypto?.randomUUID?.();
    if (!requestId) {
      setActionError("A secure request ID could not be generated. Reload and try again.");
      return;
    }

    const controller = new AbortController();
    sendControllerRef.current = controller;
    setIsSending(true);
    setActionError(null);
    setRetryRequest({ action, content, requestId });

    try {
      const turn = await sendConversationMessage(
        accessToken,
        userId,
        projectId,
        conversation.id,
        {
          action,
          content,
          client_request_id: requestId,
          expected_version: conversation.version,
        },
        controller.signal,
      );
      if (selectedIdRef.current !== conversation.id) {
        return;
      }
      setDetail((current) =>
        current && current.conversation.id === conversation.id
          ? {
              conversation: turn.conversation,
              messages: [
                ...current.messages,
                turn.user_message,
                turn.assistant_message,
              ],
            }
          : current,
      );
      updateConversationSummary(turn.conversation);
      setDraft("");
      setRetryRequest(null);
    } catch (error) {
      if (!isAbortError(error) && selectedIdRef.current === conversation.id) {
        setActionError(errorMessage(error, "The message could not be sent."));
        if (error instanceof ApiError && error.status === 409) {
          setReloadDetail((count) => count + 1);
        }
      }
    } finally {
      if (sendControllerRef.current === controller) {
        sendControllerRef.current = null;
        setIsSending(false);
      }
    }
  }

  async function handleSendForm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await handleSend(draft.trim(), "message");
  }

  async function handleRename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detail || !renameTitle.trim()) {
      return;
    }
    setActionError(null);
    try {
      const updated = await updateConversation(
        accessToken,
        userId,
        projectId,
        detail.conversation.id,
        { title: renameTitle.trim() },
      );
      setDetail((current) =>
        current ? { ...current, conversation: updated } : current,
      );
      updateConversationSummary(updated);
      setIsRenaming(false);
    } catch (error) {
      setActionError(errorMessage(error, "Conversation could not be renamed."));
    }
  }

  async function handleArchive() {
    if (!detail) {
      return;
    }
    const status: ConversationStatus =
      detail.conversation.status === "archived" ? "active" : "archived";
    setActionError(null);
    try {
      const updated = await updateConversation(
        accessToken,
        userId,
        projectId,
        detail.conversation.id,
        { status },
      );
      setDetail((current) =>
        current ? { ...current, conversation: updated } : current,
      );
      updateConversationSummary(updated);
    } catch (error) {
      setActionError(errorMessage(error, "Conversation status could not be updated."));
    }
  }

  async function handleSuggestionDecision(
    suggestionId: string,
    status: "approved" | "rejected",
  ) {
    if (!detail) {
      return;
    }
    setBusySuggestionId(suggestionId);
    setActionError(null);
    try {
      const updated = await decideSuggestion(
        accessToken,
        userId,
        projectId,
        detail.conversation.id,
        suggestionId,
        { status, expected_version: detail.conversation.version },
      );
      setDetail((current) =>
        current ? { ...current, conversation: updated } : current,
      );
      updateConversationSummary(updated);
    } catch (error) {
      setActionError(errorMessage(error, "The suggestion decision could not be saved."));
      if (error instanceof ApiError && error.status === 409) {
        setReloadDetail((count) => count + 1);
      }
    } finally {
      setBusySuggestionId(null);
    }
  }

  function updateConversationSummary(updated: Conversation) {
    setConversations((current) =>
      [updated, ...current.filter((item) => item.id !== updated.id)].sort(
        (left, right) =>
          new Date(right.updated_at).getTime() -
          new Date(left.updated_at).getTime(),
      ),
    );
  }

  const activeConversation = detail?.conversation;
  const canSend = Boolean(
    activeConversation &&
      activeConversation.status === "active" &&
      !isSending &&
      !isLoadingDetail,
  );

  return (
    <section aria-labelledby="project-conversations-title" className="mb-8">
      <div className="mb-3 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2
            className="text-xl font-semibold tracking-tight text-slate-950"
            id="project-conversations-title"
          >
            Project discovery
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Continue a saved conversation or start a new one for this project.
          </p>
        </div>
        <Button
          disabled={isCreating || isLoadingList}
          onClick={() => void handleCreateConversation()}
          type="button"
        >
          {isCreating ? "Creating…" : "New conversation"}
        </Button>
      </div>

      {loadError && (
        <Card className="mb-4 border-rose-200 bg-rose-50 p-4">
          <p className="text-sm text-rose-900" role="alert">
            {loadError}
          </p>
          <Button
            className="mt-3"
            onClick={() => setReloadDetail((count) => count + 1)}
            type="button"
            variant="secondary"
          >
            Reload conversation
          </Button>
        </Card>
      )}

      {actionError && (
        <p className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900" role="alert">
          {actionError}
        </p>
      )}

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.35fr)_minmax(300px,0.65fr)]">
        <Card className="min-w-0 p-4 sm:p-6">
          <div className="flex flex-col gap-3 border-b border-slate-200 pb-4 sm:flex-row sm:items-center">
            <label
              className="sr-only"
              htmlFor="project-conversation-select"
            >
              Select a conversation
            </label>
            <select
              className={`${inputStyles} min-w-0 flex-1`}
              disabled={isLoadingList || conversations.length === 0}
              id="project-conversation-select"
              onChange={(event) => {
                setSelectedId(event.currentTarget.value);
                setRetryRequest(null);
                setDraft("");
              }}
              value={selectedId}
            >
              {conversations.length === 0 ? (
                <option value="">No conversations yet</option>
              ) : (
                conversations.map((conversation) => (
                  <option key={conversation.id} value={conversation.id}>
                    {conversation.title}
                    {conversation.status === "archived" ? " (Archived)" : ""}
                  </option>
                ))
              )}
            </select>

            {activeConversation && (
              <div className="flex shrink-0 gap-2">
                <Button
                  onClick={() => {
                    setRenameTitle(activeConversation.title);
                    setIsRenaming((current) => !current);
                  }}
                  type="button"
                  variant="secondary"
                >
                  Rename
                </Button>
                <Button
                  onClick={() => void handleArchive()}
                  type="button"
                  variant="secondary"
                >
                  {activeConversation.status === "archived" ? "Restore" : "Archive"}
                </Button>
              </div>
            )}
          </div>

          {isRenaming && activeConversation && (
            <form
              className="mt-4 flex flex-col gap-2 sm:flex-row"
              onSubmit={(event) => void handleRename(event)}
            >
              <label className="sr-only" htmlFor="conversation-title">
                Conversation title
              </label>
              <input
                className={inputStyles}
                id="conversation-title"
                maxLength={200}
                onChange={(event) => setRenameTitle(event.currentTarget.value)}
                required
                value={renameTitle}
              />
              <Button type="submit">Save title</Button>
            </form>
          )}

          {isLoadingList || isLoadingDetail ? (
            <p className="py-10 text-center text-sm text-slate-600" role="status">
              Loading conversation…
            </p>
          ) : !detail ? (
            <div className="py-10 text-center">
              <p className="text-sm font-medium text-slate-800">
                {conversations.length === 0
                  ? "Start a project conversation"
                  : "Select a conversation"}
              </p>
              <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-slate-600">
                Your messages and discovery state will be saved with this project.
              </p>
            </div>
          ) : (
            <>
              <ol
                aria-label="Conversation messages"
                aria-live="polite"
                className="my-5 max-h-[34rem] space-y-4 overflow-y-auto"
                role="log"
              >
                {detail.messages.length === 0 ? (
                  <li className="rounded-lg bg-slate-50 p-4 text-sm leading-6 text-slate-600">
                    Start with the project details you want to clarify. The
                    assistant will use this project and the conversation history
                    to decide what to ask next.
                  </li>
                ) : (
                  detail.messages.map((message) => (
                    <li
                      className={`max-w-[92%] rounded-xl px-4 py-3 ${
                        message.role === "user"
                          ? "ml-auto bg-slate-950 text-white"
                          : "mr-auto border border-slate-200 bg-slate-50 text-slate-900"
                      }`}
                      id={`message-${message.id}`}
                      key={message.id}
                    >
                      <div className="mb-1 flex items-center justify-between gap-4 text-xs">
                        <span className="font-semibold">
                          {message.role === "user" ? "You" : "Brief Ready"}
                        </span>
                        <time
                          className={
                            message.role === "user"
                              ? "text-slate-300"
                              : "text-slate-500"
                          }
                          dateTime={message.created_at}
                        >
                          {formatTimestamp(message.created_at)}
                        </time>
                      </div>
                      <p className="whitespace-pre-wrap break-words text-sm leading-6">
                        {message.content}
                      </p>
                    </li>
                  ))
                )}
              </ol>

              {activeConversation?.status === "archived" ? (
                <p className="rounded-lg bg-slate-100 px-4 py-3 text-sm text-slate-600">
                  This conversation is archived. Restore it to continue.
                </p>
              ) : (
                <form className="border-t border-slate-200 pt-4" onSubmit={(event) => void handleSendForm(event)}>
                  <label
                    className="mb-2 block text-sm font-semibold text-slate-800"
                    htmlFor="conversation-message"
                  >
                    Your message
                  </label>
                  <textarea
                    className={`${inputStyles} min-h-28 resize-y`}
                    disabled={!canSend}
                    id="conversation-message"
                    maxLength={10_000}
                    onChange={(event) => setDraft(event.currentTarget.value)}
                    placeholder="Add project context or answer the latest question…"
                    value={draft}
                  />
                  <div className="mt-3 flex flex-col items-start justify-between gap-2 sm:flex-row sm:items-center">
                    <p className="text-xs leading-5 text-slate-500">
                      Skipping sends an explicit discovery action and does not
                      add a project fact.
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {(activeConversation?.state.unresolved_questions.length ?? 0) > 0 && (
                        <Button
                          disabled={!canSend}
                          onClick={() =>
                            void handleSend("Skip this question", "skip_question")
                          }
                          type="button"
                          variant="secondary"
                        >
                          Skip this question
                        </Button>
                      )}
                      <Button disabled={!canSend || !draft.trim()} type="submit">
                        {isSending
                        ? "Submitting…"
                        : retryRequest?.content === draft.trim() &&
                            retryRequest.action === "message"
                          ? "Retry message"
                          : "Send message"}
                      </Button>
                    </div>
                  </div>
                  {isSending && (
                    <p className="mt-2 text-sm text-slate-600" role="status">
                      Submitting your discovery action…
                    </p>
                  )}
                </form>
              )}
            </>
          )}
        </Card>

        <DiscoveryStatePanel
          busySuggestionId={busySuggestionId}
          conversation={detail?.conversation ?? null}
          onSuggestionDecision={(suggestionId, status) =>
            void handleSuggestionDecision(suggestionId, status)
          }
          state={detail?.conversation.state ?? null}
        />
      </div>
      <ProjectPlans
        accessToken={accessToken}
        conversation={detail?.conversation ?? null}
        projectId={projectId}
        userId={userId}
      />
    </section>
  );
}

interface DiscoveryStatePanelProps {
  state: DiscoveryState | null;
  conversation: Conversation | null;
  busySuggestionId: string | null;
  onSuggestionDecision: (
    suggestionId: string,
    status: "approved" | "rejected",
  ) => void;
}

function DiscoveryStatePanel({
  state,
  conversation,
  busySuggestionId,
  onSuggestionDecision,
}: DiscoveryStatePanelProps) {
  return (
    <Card className="min-w-0 p-4 sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-slate-950">
            Discovery state
          </h3>
          <p className="mt-1 text-xs text-slate-500">
            Confirmed facts remain separate from AI proposals.
          </p>
        </div>
        {conversation && (
          <span className="shrink-0 rounded-full bg-slate-100 px-2.5 py-1 text-xs text-slate-600">
            Version {conversation.version}
          </span>
        )}
      </div>

      {!state ? (
        <p className="mt-5 text-sm text-slate-500">
          State will appear after a conversation is selected.
        </p>
      ) : (
        <div className="mt-4 space-y-3">
          <div className="rounded-lg border border-sky-200 bg-sky-50/60 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-semibold text-slate-900">
                Readiness: {formatLabel(state.readiness)}
              </p>
              <span className="text-xs text-slate-600">
                {state.readiness === "ready"
                  ? "Ready for review"
                  : state.readiness === "provisional_ready"
                    ? "Provisional only"
                    : "More discovery needed"}
              </span>
            </div>
            {state.next_question_priority && (
              <p className="mt-2 text-sm leading-5 text-slate-700">
                <span className="font-semibold">Next question priority: </span>
                {state.next_question_priority}
              </p>
            )}
          </div>

          {state.understanding && (
            <UnderstandingCard understanding={state.understanding} />
          )}

          {state.facts.length > 0 && (
            <StateSection title="Typed facts and provenance" count={state.facts.length}>
              <ul className="space-y-2">
                {state.facts.map((fact, index) => (
                  <li
                    className="rounded-lg border border-slate-200 bg-white p-3"
                    key={`${fact.category}-${index}`}
                  >
                    <p className="text-sm font-medium text-slate-900">
                      {fact.detail}
                    </p>
                    <p className="mt-1 text-xs capitalize text-slate-600">
                      {formatLabel(fact.category)} · {formatLabel(fact.classification)} ·{" "}
                      {formatLabel(fact.status)}
                    </p>
                    {fact.evidence.map((evidence) => (
                      <EvidenceQuote
                        evidence={evidence}
                        key={`${evidence.source}-${evidence.message_id ?? evidence.project_id}-${evidence.quote}`}
                        tone="emerald"
                      />
                    ))}
                  </li>
                ))}
              </ul>
            </StateSection>
          )}

          <StateSection title="Confirmed information" count={state.confirmed.length}>
            {state.confirmed.length === 0 ? (
              <EmptyState>No user-confirmed information yet.</EmptyState>
            ) : (
              <ul className="space-y-3">
                {state.confirmed.map((item, index) => (
                  <li
                    className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-3"
                    key={`${item.suggestion_id ?? "stated"}-${index}`}
                  >
                    <p className="text-sm font-medium text-slate-900">
                      {item.detail}
                    </p>
                    <span className="mt-1 inline-block text-xs font-semibold text-emerald-800">
                      {item.confirmation === "user_stated"
                        ? "Stated by user"
                        : "Approved by user"}
                    </span>
                    {item.evidence.map((evidence) => (
                      <EvidenceQuote
                        evidence={evidence}
                        key={`${evidence.source}-${evidence.message_id ?? evidence.project_id}-${evidence.quote}`}
                        tone="emerald"
                      />
                    ))}
                  </li>
                ))}
              </ul>
            )}
          </StateSection>

          <StateSection
            title="Unresolved questions"
            count={state.unresolved_questions.length}
          >
            {state.unresolved_questions.length === 0 ? (
              <EmptyState>No unresolved questions recorded.</EmptyState>
            ) : (
              <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
                {state.unresolved_questions.map((question) => (
                  <li key={question}>{question}</li>
                ))}
              </ul>
            )}
          </StateSection>

          <StateSection title="Assumptions" count={state.assumptions.length}>
            {state.assumptions.length === 0 ? (
              <EmptyState>No assumptions recorded.</EmptyState>
            ) : (
              <ul className="space-y-2">
                {state.assumptions.map((item) => (
                  <li className="rounded-lg bg-amber-50 p-3" key={item.id}>
                    <p className="text-sm font-medium text-slate-900">
                      {item.statement}
                    </p>
                    <p className="mt-1 text-xs leading-5 text-slate-600">
                      {item.rationale}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </StateSection>

          <StateSection title="Conflicts" count={state.conflicts.length}>
            {state.conflicts.length === 0 ? (
              <EmptyState>No conflicts recorded.</EmptyState>
            ) : (
              <ul className="space-y-2">
                {state.conflicts.map((item) => (
                  <li className="rounded-lg bg-rose-50 p-3" key={item.id}>
                    <p className="text-sm font-medium text-slate-900">
                      {item.description}
                    </p>
                    {item.evidence.map((evidence) => (
                      <EvidenceQuote
                        evidence={evidence}
                        key={`${evidence.source}-${evidence.message_id ?? evidence.project_id}-${evidence.quote}`}
                        tone="rose"
                      />
                    ))}
                  </li>
                ))}
              </ul>
            )}
          </StateSection>

          <StateSection title="AI suggestions" count={state.suggestions.length}>
            {state.suggestions.length === 0 ? (
              <EmptyState>No suggestions recorded.</EmptyState>
            ) : (
              <ul className="space-y-2">
                {state.suggestions.map((suggestion) => (
                  <li className="rounded-lg border border-sky-200 bg-sky-50/70 p-3" key={suggestion.id}>
                    <p className="text-sm font-medium text-slate-900">
                      {suggestion.statement}
                    </p>
                    <p className="mt-1 text-xs leading-5 text-slate-600">
                      {suggestion.rationale}
                    </p>
                    <p className="mt-2 text-xs font-semibold capitalize text-sky-900">
                      {suggestion.status === "pending"
                        ? "Pending your approval — not confirmed"
                        : `You ${suggestion.status} this suggestion`}
                    </p>
                    {suggestion.status === "pending" && (
                      <div className="mt-3 flex flex-wrap gap-2">
                        <Button
                          disabled={busySuggestionId !== null}
                          onClick={() =>
                            onSuggestionDecision(suggestion.id, "approved")
                          }
                          type="button"
                        >
                          {busySuggestionId === suggestion.id
                            ? "Saving…"
                            : "Approve"}
                        </Button>
                        <Button
                          disabled={busySuggestionId !== null}
                          onClick={() =>
                            onSuggestionDecision(suggestion.id, "rejected")
                          }
                          type="button"
                          variant="secondary"
                        >
                          Reject
                        </Button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </StateSection>
        </div>
      )}
    </Card>
  );
}

function UnderstandingCard({
  understanding,
}: {
  understanding: NonNullable<DiscoveryState["understanding"]>;
}) {
  const entries = [
    ["Primary domain", understanding.primary_domain],
    ["Objective", understanding.objective],
    ["Intended users", understanding.intended_users],
    ["Current stage", understanding.stage],
    ["Main problem", understanding.main_problem],
    ["Expected outcome", understanding.expected_outcome],
  ].filter((entry): entry is [string, string] => Boolean(entry[1]));
  const uncertain = [
    ["Primary domain", understanding.primary_domain],
    ["Objective", understanding.objective],
    ["Intended users", understanding.intended_users],
    ["Current stage", understanding.stage],
    ["Main problem", understanding.main_problem],
    ["Expected outcome", understanding.expected_outcome],
  ]
    .filter((entry) => !entry[1])
    .map(([label]) => label);

  return (
    <StateSection
      title="What Brief Ready understands"
      count={entries.length + understanding.secondary_domains.length}
    >
      {entries.length === 0 && understanding.secondary_domains.length === 0 ? (
        <EmptyState>Understanding has not been established yet.</EmptyState>
      ) : (
        <dl className="grid gap-3 sm:grid-cols-2">
          {entries.map(([label, value]) => (
            <div key={label}>
              <dt className="text-xs font-semibold text-slate-500">{label}</dt>
              <dd className="mt-1 text-sm leading-5 text-slate-800">{value}</dd>
            </div>
          ))}
          {understanding.secondary_domains.map(({ domain, rationale }, index) => (
            <div key={`${domain}-${index}`}>
              <dt className="text-xs font-semibold text-slate-500">
                Secondary domain
              </dt>
              <dd className="mt-1 text-sm leading-5 text-slate-800">
                {domain} — {rationale}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {(understanding.suggested_project_type ||
        understanding.suggested_custom_project_type ||
        understanding.selected_type_fit) && (
        <div className="mt-3 rounded-md border border-violet-200 bg-violet-50 p-3">
          <p className="text-xs font-semibold uppercase tracking-wide text-violet-900">
            Type-fit suggestion · not applied
          </p>
          <p className="mt-1 text-sm text-slate-800">
            {understanding.suggested_project_type === "other"
              ? understanding.suggested_custom_project_type || "Other / custom"
              : understanding.suggested_project_type?.replaceAll("_", " ") ||
                "No alternative type suggested"}
            {understanding.selected_type_fit
              ? ` · ${formatLabel(understanding.selected_type_fit)}`
              : ""}
          </p>
          {understanding.confidence !== null && (
            <p className="mt-1 text-xs text-slate-600">
              Confidence: {Math.round(understanding.confidence * 100)}%
            </p>
          )}
        </div>
      )}
      {understanding.selected_type_fit === "uncertain" && (
        <p className="mt-2 text-xs text-amber-800">
          Project type fit is uncertain; confirm or correct it during discovery.
        </p>
      )}
      {uncertain.length > 0 && (
        <p className="mt-3 text-xs leading-5 text-amber-800">
          <span className="font-semibold">Not yet understood: </span>
          {uncertain.join(", ")}.
        </p>
      )}
    </StateSection>
  );
}

function StateSection({
  title,
  count,
  children,
}: {
  title: string;
  count: number;
  children: ReactNode;
}) {
  return (
    <details className="rounded-lg border border-slate-200" open>
      <summary className="flex cursor-pointer items-center justify-between gap-3 px-3 py-2.5 text-sm font-semibold text-slate-800">
        <span>{title}</span>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">
          {count}
        </span>
      </summary>
      <div className="border-t border-slate-100 p-3">{children}</div>
    </details>
  );
}

function EmptyState({ children }: { children: ReactNode }) {
  return <p className="text-sm text-slate-500">{children}</p>;
}

function EvidenceQuote({
  evidence,
  tone,
}: {
  evidence: {
    source: "conversation_message" | "project_description";
    message_id: string | null;
    project_id: string | null;
    quote: string;
  };
  tone: "emerald" | "rose";
}) {
  return (
    <blockquote
      className={`mt-2 border-l-2 pl-2 text-xs leading-5 text-slate-700 ${
        tone === "emerald" ? "border-emerald-300" : "border-rose-300"
      }`}
    >
      {evidence.message_id ? (
        <a
          className="underline underline-offset-2"
          href={`#message-${evidence.message_id}`}
        >
          “{evidence.quote}”
        </a>
      ) : (
        <>
          <span className="font-semibold">Project description: </span>
          “{evidence.quote}”
        </>
      )}
    </blockquote>
  );
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function formatLabel(value: string): string {
  return value.replaceAll("_", " ");
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}
