"use client";

import {
  useEffect,
  useState,
  type FormEvent,
  type ChangeEvent,
} from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/components/auth-provider";
import { apiRequest } from "@/lib/api";

type OnboardingMessage = {
  role: "assistant" | "user";
  content: string;
};

type DraftBullet = {
  text: string;
  evidence: string;
};

type DraftExperience = {
  title: string;
  company: string;
  date_range: string;
  evidence: string;
  bullets: DraftBullet[];
};

type CVDraft = {
  headline: string;
  headline_evidence: string[];
  summary: string;
  summary_evidence: string[];
  skills: { name: string; evidence: string }[];
  experience: DraftExperience[];
  education: {
    institution: string;
    qualification: string;
    field_of_study: string;
    date_range: string;
    evidence: string;
  }[];
  projects: {
    name: string;
    role: string;
    description: string;
    evidence: string;
    bullets: DraftBullet[];
  }[];
  certifications: { name: string; issuer: string; evidence: string }[];
};

type IntakeExperience = {
  title: string;
  company: string;
  start_date: string;
  end_date: string;
  responsibilities: string;
  achievements: string;
};

type IntakeEducation = {
  qualification: string;
  institution: string;
  field_of_study: string;
  graduation_year: string;
};

type IntakeProject = {
  name: string;
  role: string;
  description: string;
};

type CareerIntake = {
  years_experience: number | null;
  introduction: string;
  experiences: IntakeExperience[];
  education: IntakeEducation[];
  technical_skills: string[];
  soft_skills: string[];
  projects: IntakeProject[];
  certifications: string[];
};

const EMPTY_INTAKE: CareerIntake = {
  years_experience: null,
  introduction: "",
  experiences: [],
  education: [],
  technical_skills: [],
  soft_skills: [],
  projects: [],
  certifications: [],
};

const blankExperience = (): IntakeExperience => ({
  title: "",
  company: "",
  start_date: "",
  end_date: "",
  responsibilities: "",
  achievements: "",
});

const blankEducation = (): IntakeEducation => ({
  qualification: "",
  institution: "",
  field_of_study: "",
  graduation_year: "",
});

const blankProject = (): IntakeProject => ({
  name: "",
  role: "",
  description: "",
});

type CVDocument = {
  id: number;
  status: "processing" | "review" | "approved" | "failed";
  original_filename: string;
  extracted_data: Record<string, unknown>;
  error_message: string;
};

type OnboardingSession = {
  id: number;
  mode: "resume" | "guided";
  status:
    | "in_progress"
    | "interview"
    | "interview_ready"
    | "draft_review"
    | "resume_review"
    | "completed";
  candidate_name: string;
  target_roles: string[];
  preferred_locations: string[];
  preferred_work_type: string;
  messages: OnboardingMessage[];
  intake_data: CareerIntake;
  cv_draft: CVDraft;
  cv_document: CVDocument | null;
};

type SessionResponse = { session: OnboardingSession | null };

const workStyles = [
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "On-site" },
];

function splitValues(value: string) {
  return value.split(",").map((item) => item.trim()).filter(Boolean);
}

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}

function describeEntries(value: unknown, primaryFields: string[]) {
  if (!Array.isArray(value)) return [];
  return value.flatMap((entry) => {
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) return [];
    const fields = entry as Record<string, unknown>;
    const title = primaryFields
      .map((field) => fields[field])
      .find((item): item is string => typeof item === "string" && Boolean(item.trim()));
    const detail = Object.values(fields)
      .filter((item): item is string => typeof item === "string" && Boolean(item.trim()))
      .slice(1, 3)
      .join(" · ");
    return title ? [{ title, detail }] : [];
  });
}

function updateBullet(
  draft: CVDraft,
  experienceIndex: number,
  bulletIndex: number,
  text: string,
): CVDraft {
  const experience = draft.experience.map((item, index) => {
    if (index !== experienceIndex) return item;
    return {
      ...item,
      bullets: item.bullets.map((bullet, index) =>
        index === bulletIndex ? { ...bullet, text } : bullet,
      ),
    };
  });
  return { ...draft, experience };
}

export default function SetupPage() {
  const router = useRouter();
  const { accessToken, user, isLoading } = useAuth();
  const queryClient = useQueryClient();
  const [stage, setStage] = useState<"goals" | "choice">("goals");
  const [candidateNameInput, setCandidateNameInput] = useState<string | null>(null);
  const [targetRoleInput, setTargetRoleInput] = useState("");
  const [locationInput, setLocationInput] = useState("");
  const [workType, setWorkType] = useState("");
  const [editedIntake, setEditedIntake] = useState<CareerIntake | null>(null);
  const [editedDraft, setEditedDraft] = useState<CVDraft | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const sessionQuery = useQuery({
    queryKey: ["onboarding", "session"],
    queryFn: () => apiRequest<SessionResponse>("/onboarding/", { accessToken }),
    enabled: Boolean(accessToken),
    retry: false,
  });
  const session = sessionQuery.data?.session ?? null;
  const draft = editedDraft ?? session?.cv_draft ?? null;
  const intake = editedIntake ?? {
    ...EMPTY_INTAKE,
    ...(session?.intake_data ?? {}),
  };
  const candidateName =
    candidateNameInput ?? `${user?.first_name ?? ""} ${user?.last_name ?? ""}`.trim();

  function saveSession(value: OnboardingSession | null) {
    queryClient.setQueryData<SessionResponse>(["onboarding", "session"], { session: value });
  }

  useEffect(() => {
    if (!isLoading && !accessToken) router.replace("/login");
  }, [accessToken, isLoading, router]);

  useEffect(() => {
    if (session?.status === "completed") router.replace("/");
  }, [router, session?.status]);

  async function beginSetup(mode: "resume" | "guided") {
    if (!accessToken) return;
    const targetRoles = splitValues(targetRoleInput);
    if (!targetRoles.length) {
      setError("Add at least one role you would like to explore.");
      setStage("goals");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const response = await apiRequest<SessionResponse>("/onboarding/", {
        method: "POST",
        accessToken,
        body: {
          mode,
          candidate_name: candidateName.trim(),
          target_roles: targetRoles,
          preferred_locations: splitValues(locationInput),
          preferred_work_type: workType,
        },
      });
      saveSession(response.session);
      setEditedDraft(response.session?.cv_draft ?? null);
      setStage("choice");
    } catch (caughtError) {
      setError(errorMessage(caughtError));
    } finally {
      setBusy(false);
    }
  }

  async function uploadCV() {
    if (!accessToken || !selectedFile) {
      setError("Choose a PDF or DOCX file first.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.set("file", selectedFile);
      const document = await apiRequest<CVDocument>("/cvs/", {
        method: "POST",
        accessToken,
        body: formData,
      });
      if (document.status === "failed") {
        throw new Error(document.error_message || "We could not read this CV.");
      }
      const response = await apiRequest<SessionResponse>("/onboarding/cv-document/", {
        method: "PATCH",
        accessToken,
        body: { cv_document_id: document.id },
      });
      saveSession(response.session);
    } catch (caughtError) {
      setError(errorMessage(caughtError));
    } finally {
      setBusy(false);
    }
  }

  async function removeAttachedDocument() {
    if (!accessToken) return;
    setBusy(true);
    setError(null);
    try {
      const response = await apiRequest<SessionResponse>("/onboarding/cv-document/", {
        method: "PATCH",
        accessToken,
        body: { cv_document_id: null },
      });
      saveSession(response.session);
    } catch (caughtError) {
      setError(errorMessage(caughtError));
    } finally {
      setBusy(false);
    }
  }

  function updateIntake(update: Partial<CareerIntake>) {
    setEditedIntake({ ...intake, ...update });
  }

  function updateExperience(index: number, update: Partial<IntakeExperience>) {
    updateIntake({
      experiences: intake.experiences.map((item, itemIndex) =>
        itemIndex === index ? { ...item, ...update } : item,
      ),
    });
  }

  function updateEducation(index: number, update: Partial<IntakeEducation>) {
    updateIntake({
      education: intake.education.map((item, itemIndex) =>
        itemIndex === index ? { ...item, ...update } : item,
      ),
    });
  }

  function updateProject(index: number, update: Partial<IntakeProject>) {
    updateIntake({
      projects: intake.projects.map((item, itemIndex) =>
        itemIndex === index ? { ...item, ...update } : item,
      ),
    });
  }

  async function generateIntakeDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !session) return;
    const experiences = intake.experiences.filter(
      (item) => item.title.trim() || item.company.trim(),
    );
    const education = intake.education.filter(
      (item) => item.qualification.trim() || item.institution.trim(),
    );
    const projects = intake.projects.filter(
      (item) => item.name.trim() && item.description.trim(),
    );
    const payload = { ...intake, experiences, education, projects };
    if (!experiences.length && !education.length && !projects.length) {
      setError("Add at least one experience, education entry, or project to build your CV.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const saved = await apiRequest<SessionResponse>("/onboarding/intake/", {
        method: "PATCH",
        accessToken,
        body: payload,
      });
      saveSession(saved.session);
      const response = await apiRequest<SessionResponse>("/onboarding/cv-draft/", {
        method: "POST",
        accessToken,
        body: {},
      });
      saveSession(response.session);
      setEditedDraft(response.session?.cv_draft ?? null);
    } catch (caughtError) {
      setError(errorMessage(caughtError));
    } finally {
      setBusy(false);
    }
  }

  async function finishResumeSetup() {
    if (!accessToken || !session?.cv_document) return;
    setBusy(true);
    setError(null);
    try {
      await apiRequest(`/cvs/${session.cv_document.id}/approve/`, {
        method: "POST",
        accessToken,
        body: {},
      });
      await apiRequest("/onboarding/complete/", {
        method: "POST",
        accessToken,
        body: {},
      });
      router.replace("/");
    } catch (caughtError) {
      setError(errorMessage(caughtError));
    } finally {
      setBusy(false);
    }
  }

  async function finishGeneratedSetup() {
    if (!accessToken || !draft) return;
    setBusy(true);
    setError(null);
    try {
      await apiRequest<SessionResponse>("/onboarding/draft/", {
        method: "PATCH",
        accessToken,
        body: { cv_draft: draft },
      });
      await apiRequest("/onboarding/complete/", {
        method: "POST",
        accessToken,
        body: {},
      });
      router.replace("/");
    } catch (caughtError) {
      setError(errorMessage(caughtError));
    } finally {
      setBusy(false);
    }
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    setSelectedFile(event.target.files?.[0] ?? null);
    setError(null);
  }

  if (isLoading || !accessToken || sessionQuery.isLoading) {
    return (
      <main className="setup-loading" aria-live="polite">
        <span className="brand-mark">C</span>
        <p>Preparing your career setup…</p>
      </main>
    );
  }

  if (sessionQuery.isError) {
    return (
      <main className="setup-loading">
        <p role="alert">{errorMessage(sessionQuery.error)}</p>
        <button className="setup-button primary" onClick={() => void sessionQuery.refetch()}>
          Try again
        </button>
      </main>
    );
  }

  const step = !session
    ? (stage === "goals" ? 1 : 2)
    : (session.status === "draft_review" || session.status === "resume_review" ? 3 : 2);
  const cvData = session?.cv_document?.extracted_data;
  const extractedSkills = Array.isArray(cvData?.skills)
    ? cvData.skills.filter((skill): skill is string => typeof skill === "string")
    : [];
  const extractedSummary =
    typeof cvData?.summary === "string" ? cvData.summary : "";
  const extractedExperience = describeEntries(cvData?.experience, ["title", "job_title", "text"]);
  const extractedEducation = describeEntries(cvData?.education, ["qualification", "degree", "institution"]);
  const extractedProjects = describeEntries(cvData?.projects, ["name", "title"]);
  const visibleExperience = intake.experiences.filter((item) => item.title || item.company);
  const visibleEducation = intake.education.filter((item) => item.qualification || item.institution);

  return (
    <main className="setup-page">
      <header className="setup-nav">
        <Link className="setup-brand" href="/">
          <span className="brand-mark">C</span>
          <span>Career Intelligence</span>
        </Link>
        <div className="setup-secure"><span /> Private workspace</div>
      </header>

      <div className={`setup-wrap ${session?.mode === "guided" && session.status !== "draft_review" ? "wide" : ""}`}>
        <div className="setup-heading">
          <span className="setup-kicker">A STRONGER NEXT STEP STARTS HERE</span>
          <h1>Let’s build your career profile</h1>
          <p>Share what you’re looking for. We’ll help turn your experience into a clear starting point.</p>
        </div>

        <div className="setup-progress" aria-label={`Step ${step} of 3`}>
          {[
            ["01", "Your goals"],
            ["02", "Your background"],
            ["03", "Review and finish"],
          ].map(([number, label], index) => (
            <div className={`setup-progress-step ${step >= index + 1 ? "active" : ""}`} key={number}>
              <span className="setup-step-number">{number}</span>
              <span>{label}</span>
              {index < 2 && <span className="setup-step-line" />}
            </div>
          ))}
        </div>

        {error && <div className="setup-alert" role="alert">{error}</div>}

        {!session && stage === "goals" && (
          <section className="setup-card setup-goals">
            <div className="setup-card-top">
              <span className="setup-icon">✦</span>
              <div>
                <span className="setup-card-eyebrow">FIRST, THE DIRECTION</span>
                <h2>What kind of work are you looking for?</h2>
                <p>This helps us tailor your profile and the opportunities you see.</p>
              </div>
            </div>
            <div className="setup-form-grid">
              <label className="setup-field setup-field-wide">
                Your name <span className="setup-optional">optional</span>
                <input
                  autoComplete="name"
                  onChange={(event) => setCandidateNameInput(event.target.value)}
                  placeholder="How should we address you?"
                  value={candidateName}
                />
              </label>
              <label className="setup-field setup-field-wide">
                Roles you’re interested in
                <input
                  onChange={(event) => setTargetRoleInput(event.target.value)}
                  placeholder="e.g. Product Designer, UX Researcher"
                  value={targetRoleInput}
                />
                <small>Separate multiple roles with a comma.</small>
              </label>
              <label className="setup-field">
                Preferred locations <span className="setup-optional">optional</span>
                <input
                  onChange={(event) => setLocationInput(event.target.value)}
                  placeholder="e.g. London, Remote"
                  value={locationInput}
                />
                <small>Separate multiple locations with a comma.</small>
              </label>
              <fieldset className="setup-field setup-work-types">
                <legend>Work style <span className="setup-optional">optional</span></legend>
                <div className="setup-choice-pills">
                  {workStyles.map((option) => (
                    <button
                      aria-pressed={workType === option.value}
                      className={workType === option.value ? "selected" : ""}
                      key={option.value}
                      onClick={() => setWorkType(workType === option.value ? "" : option.value)}
                      type="button"
                    >
                      {option.label}
                    </button>
                  ))}
                </div>
              </fieldset>
            </div>
            <div className="setup-card-footer">
              <span><span className="setup-lock">⌑</span> You can change these preferences any time.</span>
              <button
                className="setup-button primary"
                onClick={() => {
                  setError(null);
                  if (!splitValues(targetRoleInput).length) {
                    setError("Add at least one role you would like to explore.");
                    return;
                  }
                  setStage("choice");
                }}
                type="button"
              >
                Continue <span aria-hidden="true">→</span>
              </button>
            </div>
          </section>
        )}

        {!session && stage === "choice" && (
          <section className="setup-card">
            <button className="setup-back" onClick={() => setStage("goals")} type="button">
              <span aria-hidden="true">←</span> Back to your goals
            </button>
            <div className="setup-choice-heading">
              <span className="setup-card-eyebrow">YOUR BACKGROUND</span>
              <h2>How would you like to get started?</h2>
              <p>There’s no wrong starting point. You can review everything before it’s saved.</p>
            </div>
            <div className="setup-path-grid">
              <button
                className="setup-path-card"
                disabled={busy}
                onClick={() => void beginSetup("resume")}
                type="button"
              >
                <span className="setup-path-icon">↥</span>
                <strong>I have a CV</strong>
                <span>Upload your resume and review the experience we find.</span>
                <span className="setup-path-action">Upload a CV <b>→</b></span>
              </button>
              <button
                className="setup-path-card highlighted"
                disabled={busy}
                onClick={() => void beginSetup("guided")}
                type="button"
              >
                <span className="setup-path-icon">✦</span>
                <strong>Help me create one</strong>
                <span>Fill in a few simple CV sections with an AI co-pilot by your side.</span>
                <span className="setup-path-action">Build my CV <b>→</b></span>
              </button>
            </div>
            <p className="setup-privacy-note">Your profile is not changed until you review and approve it. Interview answers are processed by the AI provider configured for this app.</p>
          </section>
        )}

        {session?.mode === "resume" && session.status === "in_progress" && (
          <section className="setup-card">
            <button className="setup-back" onClick={() => saveSession(null)} type="button">
              <span aria-hidden="true">←</span> Choose another way
            </button>
            <div className="setup-choice-heading">
              <span className="setup-card-eyebrow">UPLOAD YOUR CV</span>
              <h2>Bring your experience with you</h2>
              <p>Upload a PDF or DOCX. We’ll extract a draft for you to review before anything is added.</p>
            </div>
            <label className="setup-upload" htmlFor="cv-upload">
              <span className="setup-upload-icon">↑</span>
              <strong>{selectedFile ? selectedFile.name : "Choose your CV to upload"}</strong>
              <span>{selectedFile ? "Ready to review" : "PDF or DOCX · Max 10 MB"}</span>
              <input
                accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                id="cv-upload"
                onChange={handleFileChange}
                type="file"
              />
              <span className="setup-upload-browse">Browse files</span>
            </label>
            <div className="setup-card-footer">
              <span>We’ll show you the extracted information before saving.</span>
              <button
                className="setup-button primary"
                disabled={busy || !selectedFile}
                onClick={() => void uploadCV()}
                type="button"
              >
                {busy ? "Reading your CV…" : "Upload and review"} <span aria-hidden="true">→</span>
              </button>
            </div>
          </section>
        )}

        {session?.mode === "resume" && session.status === "resume_review" && session.cv_document && (
          <section className="setup-card">
            <div className="setup-choice-heading">
              <span className="setup-card-eyebrow">REVIEW YOUR CV</span>
              <h2>Here’s what we found</h2>
              <p>Check the extracted details. Approving applies the confirmed skills and summary to your profile.</p>
            </div>
            <div className="setup-review-file"><span>▤</span><strong>{session.cv_document.original_filename}</strong><span className="setup-review-status">Ready for review</span></div>
            {extractedSummary && (
              <div className="setup-review-section">
                <h3>Professional summary</h3>
                <p>{extractedSummary}</p>
              </div>
            )}
            {extractedSkills.length > 0 && (
              <div className="setup-review-section">
                <h3>Skills found</h3>
                <div className="setup-skill-list">
                  {extractedSkills.map((skill) => <span key={skill}>{skill}</span>)}
                </div>
              </div>
            )}
            {[
              ["Experience", extractedExperience],
              ["Education", extractedEducation],
              ["Projects", extractedProjects],
            ].map(([label, entries]) => (
              Array.isArray(entries) && entries.length > 0 ? (
                <div className="setup-review-section" key={label as string}>
                  <h3>{label as string}</h3>
                  {entries.map((entry, index) => (
                    <p className="setup-review-entry" key={`${entry.title}-${index}`}>
                      <strong>{entry.title}</strong>{entry.detail && ` · ${entry.detail}`}
                    </p>
                  ))}
                </div>
              ) : null
            ))}
            <p className="setup-review-note">Your original file stays private. You can edit profile details later.</p>
            <div className="setup-card-footer">
              <button className="setup-back" disabled={busy} onClick={() => void removeAttachedDocument()} type="button">
                Upload a different file
              </button>
              <button
                className="setup-button primary"
                disabled={busy}
                onClick={() => void finishResumeSetup()}
                type="button"
              >
                {busy ? "Saving your profile…" : "Approve and finish"} <span aria-hidden="true">→</span>
              </button>
            </div>
          </section>
        )}

        {session?.mode === "guided" && ["interview", "interview_ready"].includes(session.status) && (
          <div className="setup-builder-layout">
            <form className="setup-builder-form" onSubmit={(event) => void generateIntakeDraft(event)}>
              <div className="setup-builder-header">
                <div className="setup-builder-mark">✦</div>
                <div>
                  <span className="setup-card-eyebrow">YOUR CV WORKSPACE</span>
                  <h2>Build your story, section by section</h2>
                  <p>No interview, no perfect wording needed. Add what you know; your AI co-pilot shapes it into a polished first draft.</p>
                </div>
                <span className="setup-time-chip">About 5 min</span>
              </div>

              <section className="setup-intake-section">
                <div className="setup-intake-section-head">
                  <span className="setup-section-number">01</span>
                  <div>
                    <h3>Your professional snapshot</h3>
                    <p>A little context gives your CV a strong opening.</p>
                  </div>
                </div>
                <div className="setup-intake-fields">
                  <label className="setup-field">
                    Years of professional experience
                    <div className="setup-input-suffix">
                      <input
                        max={60}
                        min={0}
                        onChange={(event) => updateIntake({
                          years_experience: event.target.value === "" ? null : Number(event.target.value),
                        })}
                        placeholder="e.g. 4"
                        type="number"
                        value={intake.years_experience ?? ""}
                      />
                      <span>years</span>
                    </div>
                    <small>Include paid work, freelance, internships, and relevant volunteering. It’s okay to leave this blank.</small>
                  </label>
                  <label className="setup-field">
                    A short introduction <span className="setup-optional">optional</span>
                    <textarea
                      maxLength={1500}
                      onChange={(event) => updateIntake({ introduction: event.target.value })}
                      placeholder="What kind of work do you do? What are you proud of, or hoping to do next?"
                      rows={3}
                      value={intake.introduction}
                    />
                    <small>Your assistant can turn rough notes into a crisp professional summary.</small>
                  </label>
                </div>
              </section>

              <section className="setup-intake-section">
                <div className="setup-intake-section-head">
                  <span className="setup-section-number">02</span>
                  <div>
                    <h3>Work and volunteer experience</h3>
                    <p>Add each role separately. Real duties and outcomes make great CV details.</p>
                  </div>
                  <span className="setup-section-count">{intake.experiences.length} added</span>
                </div>
                {intake.experiences.map((experience, index) => (
                  <div className="setup-intake-entry" key={`experience-${index}`}>
                    <div className="setup-intake-entry-heading">
                      <strong>Experience {index + 1}</strong>
                      <button
                        className="setup-remove-entry"
                        onClick={() => updateIntake({
                          experiences: intake.experiences.filter((_, itemIndex) => itemIndex !== index),
                        })}
                        type="button"
                      >
                        Remove
                      </button>
                    </div>
                    <div className="setup-intake-fields two">
                      <label className="setup-field">
                        Role or position
                        <input
                          onChange={(event) => updateExperience(index, { title: event.target.value })}
                          placeholder="e.g. Customer Support Associate"
                          value={experience.title}
                        />
                      </label>
                      <label className="setup-field">
                        Company or organization
                        <input
                          onChange={(event) => updateExperience(index, { company: event.target.value })}
                          placeholder="e.g. Acme Studio"
                          value={experience.company}
                        />
                      </label>
                      <label className="setup-field">
                        From <span className="setup-optional">year or month/year</span>
                        <input
                          onChange={(event) => updateExperience(index, { start_date: event.target.value })}
                          placeholder="2021"
                          value={experience.start_date}
                        />
                      </label>
                      <label className="setup-field">
                        To <span className="setup-optional">or “Present”</span>
                        <input
                          onChange={(event) => updateExperience(index, { end_date: event.target.value })}
                          placeholder="Present"
                          value={experience.end_date}
                        />
                      </label>
                      <label className="setup-field setup-field-wide">
                        What did you do?
                        <textarea
                          maxLength={2000}
                          onChange={(event) => updateExperience(index, { responsibilities: event.target.value })}
                          placeholder="What did a typical day involve? Who did you work with? What tools or skills did you use?"
                          rows={3}
                          value={experience.responsibilities}
                        />
                        <small className="setup-coach-prompt">✦ Try: “I helped [who] with [what] by using [how].” Notes and fragments are perfect.</small>
                      </label>
                      <label className="setup-field setup-field-wide">
                        A result or moment you’re proud of <span className="setup-optional">optional</span>
                        <textarea
                          maxLength={1000}
                          onChange={(event) => updateExperience(index, { achievements: event.target.value })}
                          placeholder="Did you improve something, solve a tricky problem, receive good feedback, or meet a goal?"
                          rows={2}
                          value={experience.achievements}
                        />
                        <small>Numbers are great if you know them—but never guess or make one up.</small>
                      </label>
                    </div>
                  </div>
                ))}
                <div className="setup-experience-actions">
                  <button
                    className="setup-add-entry"
                    onClick={() => updateIntake({ experiences: [...intake.experiences, blankExperience()] })}
                    type="button"
                  >
                    <span>＋</span> Add another experience
                  </button>
                  {!intake.experiences.length && (
                    <span className="setup-no-experience">New to work? Start with volunteering, internships, or projects.</span>
                  )}
                </div>
              </section>

              <section className="setup-intake-section">
                <div className="setup-intake-section-head">
                  <span className="setup-section-number">03</span>
                  <div>
                    <h3>Education and training</h3>
                    <p>Formal education, courses, and vocational training all count.</p>
                  </div>
                  <span className="setup-section-count">{intake.education.length} added</span>
                </div>
                {intake.education.map((education, index) => (
                  <div className="setup-intake-entry compact" key={`education-${index}`}>
                    <div className="setup-intake-entry-heading">
                      <strong>Education {index + 1}</strong>
                      <button
                        className="setup-remove-entry"
                        onClick={() => updateIntake({
                          education: intake.education.filter((_, itemIndex) => itemIndex !== index),
                        })}
                        type="button"
                      >
                        Remove
                      </button>
                    </div>
                    <div className="setup-intake-fields two">
                      <label className="setup-field">
                        Qualification or course
                        <input
                          onChange={(event) => updateEducation(index, { qualification: event.target.value })}
                          placeholder="e.g. BSc, apprenticeship, UX certificate"
                          value={education.qualification}
                        />
                      </label>
                      <label className="setup-field">
                        School or provider
                        <input
                          onChange={(event) => updateEducation(index, { institution: event.target.value })}
                          placeholder="Institution name"
                          value={education.institution}
                        />
                      </label>
                      <label className="setup-field">
                        Subject <span className="setup-optional">optional</span>
                        <input
                          onChange={(event) => updateEducation(index, { field_of_study: event.target.value })}
                          placeholder="e.g. Computer Science"
                          value={education.field_of_study}
                        />
                      </label>
                      <label className="setup-field">
                        Graduation year <span className="setup-optional">optional</span>
                        <input
                          onChange={(event) => updateEducation(index, { graduation_year: event.target.value })}
                          placeholder="e.g. 2022"
                          value={education.graduation_year}
                        />
                      </label>
                    </div>
                  </div>
                ))}
                <button
                  className="setup-add-entry"
                  onClick={() => updateIntake({ education: [...intake.education, blankEducation()] })}
                  type="button"
                >
                  <span>＋</span> Add education
                </button>
              </section>

              <section className="setup-intake-section">
                <div className="setup-intake-section-head">
                  <span className="setup-section-number">04</span>
                  <div>
                    <h3>Skills and strengths</h3>
                    <p>Include tools you use and the ways you work with others.</p>
                  </div>
                </div>
                <div className="setup-intake-fields">
                  <label className="setup-field">
                    Technical skills and tools
                    <input
                      onChange={(event) => updateIntake({ technical_skills: splitValues(event.target.value) })}
                      placeholder="e.g. Excel, Python, Figma, bookkeeping"
                      value={intake.technical_skills.join(", ")}
                    />
                    <small>Separate skills with commas. Only list skills you’re comfortable discussing.</small>
                  </label>
                  <label className="setup-field">
                    People and transferable skills <span className="setup-optional">optional</span>
                    <input
                      onChange={(event) => updateIntake({ soft_skills: splitValues(event.target.value) })}
                      placeholder="e.g. mentoring, communication, problem-solving"
                      value={intake.soft_skills.join(", ")}
                    />
                    <small>Think about how you work: organizing, explaining, leading, helping, or adapting.</small>
                  </label>
                </div>
              </section>

              <section className="setup-intake-section">
                <div className="setup-intake-section-head">
                  <span className="setup-section-number">05</span>
                  <div>
                    <h3>Projects and certifications</h3>
                    <p>Optional ways to show what you can do beyond a job title.</p>
                  </div>
                </div>
                {intake.projects.map((project, index) => (
                  <div className="setup-intake-entry compact" key={`project-${index}`}>
                    <div className="setup-intake-entry-heading">
                      <strong>Project {index + 1}</strong>
                      <button
                        className="setup-remove-entry"
                        onClick={() => updateIntake({
                          projects: intake.projects.filter((_, itemIndex) => itemIndex !== index),
                        })}
                        type="button"
                      >
                        Remove
                      </button>
                    </div>
                    <div className="setup-intake-fields two">
                      <label className="setup-field">
                        Project name
                        <input
                          onChange={(event) => updateProject(index, { name: event.target.value })}
                          placeholder="What did you work on?"
                          value={project.name}
                        />
                      </label>
                      <label className="setup-field">
                        Your role <span className="setup-optional">optional</span>
                        <input
                          onChange={(event) => updateProject(index, { role: event.target.value })}
                          placeholder="e.g. Organizer, designer"
                          value={project.role}
                        />
                      </label>
                      <label className="setup-field setup-field-wide">
                        What did you make or accomplish?
                        <textarea
                          maxLength={1500}
                          onChange={(event) => updateProject(index, { description: event.target.value })}
                          placeholder="A few words about what you built, organized, or learned."
                          rows={2}
                          value={project.description}
                        />
                      </label>
                    </div>
                  </div>
                ))}
                <button
                  className="setup-add-entry"
                  onClick={() => updateIntake({ projects: [...intake.projects, blankProject()] })}
                  type="button"
                >
                  <span>＋</span> Add a project
                </button>
                <label className="setup-field setup-certification-field">
                  Certifications or courses <span className="setup-optional">optional</span>
                  <input
                    onChange={(event) => updateIntake({ certifications: splitValues(event.target.value) })}
                    placeholder="e.g. First Aid, Google Analytics"
                    value={intake.certifications.join(", ")}
                  />
                  <small>Separate items with commas.</small>
                </label>
              </section>

              <div className="setup-builder-submit">
                <div>
                  <strong>You’re in control</strong>
                  <span>Review and edit the CV before anything is added to your profile.</span>
                </div>
                <button className="setup-button primary" disabled={busy} type="submit">
                  {busy ? "Your AI co-pilot is building your CV…" : "Create my ATS-ready CV"}
                  <span aria-hidden="true">→</span>
                </button>
              </div>
            </form>

            <aside className="setup-builder-side">
              <div className="setup-live-preview">
                <div className="setup-preview-toolbar">
                  <div><span className="setup-preview-dot" /><strong>LIVE CV PREVIEW</strong></div>
                  <span>ATS FRIENDLY</span>
                </div>
                <article className="setup-resume-paper">
                  <header className="setup-resume-header">
                    <h2>{candidateName || "Your Name"}</h2>
                    <p>{splitValues(targetRoleInput).join("  ·  ") || "Target role"}</p>
                    <span>{user?.email || "email@example.com"}{locationInput && `  ·  ${splitValues(locationInput).join(", ")}`}</span>
                  </header>
                  <div className="setup-resume-body">
                    {(intake.introduction || intake.years_experience !== null) && (
                      <section>
                        <h3>Professional Summary</h3>
                        <p>{intake.introduction || `${intake.years_experience} years of professional experience.`}</p>
                      </section>
                    )}
                    <section>
                      <h3>Experience{visibleExperience.length ? ` (${visibleExperience.length})` : ""}</h3>
                      {visibleExperience.length ? (
                        visibleExperience.map((item, index) => (
                          <div className="setup-resume-item" key={`preview-exp-${index}`}>
                            <strong>{item.title || "Role"}{item.company && ` · ${item.company}`}</strong>
                            <span>{[item.start_date, item.end_date].filter(Boolean).join(" — ")}</span>
                            {item.responsibilities && <p>{item.responsibilities}</p>}
                            {item.achievements && <p>{item.achievements}</p>}
                          </div>
                        ))
                      ) : <p className="setup-preview-placeholder">Your roles will appear here</p>}
                    </section>
                    <section>
                      <h3>Education</h3>
                      {visibleEducation.length ? (
                        visibleEducation.map((item, index) => (
                          <div className="setup-resume-item" key={`preview-edu-${index}`}>
                            <strong>{item.qualification || "Qualification"}</strong>
                            <span>{[item.institution, item.graduation_year].filter(Boolean).join(" · ")}</span>
                          </div>
                        ))
                      ) : <p className="setup-preview-placeholder">Add education, training, or a course</p>}
                    </section>
                    <section>
                      <h3>Skills</h3>
                      {[...intake.technical_skills, ...intake.soft_skills].length ? (
                        <p>{[...intake.technical_skills, ...intake.soft_skills].join(" · ")}</p>
                      ) : <p className="setup-preview-placeholder">Your skills will appear here</p>}
                    </section>
                    {intake.projects.some((item) => item.name) && (
                      <section>
                        <h3>Projects</h3>
                        {intake.projects.filter((item) => item.name).map((item, index) => (
                          <div className="setup-resume-item" key={`preview-project-${index}`}>
                            <strong>{item.name}</strong>
                            {item.description && <p>{item.description}</p>}
                          </div>
                        ))}
                      </section>
                    )}
                  </div>
                </article>
              </div>

              <div className="setup-coach-card">
                <div className="setup-coach-title"><span>✦</span><div><strong>Your AI co-pilot</strong><small>Here to make the hard part easier</small></div></div>
                <p>Don’t worry about sounding impressive yet. Tell us what actually happened—in your own words—and I’ll shape it into clear, professional CV language.</p>
                <div className="setup-coach-example">
                  <span>ROUGH NOTE</span>
                  <p>“I helped with customer problems and showed new people what to do.”</p>
                  <span className="setup-coach-arrow">↓</span>
                  <span>THE AI WILL HELP SHAPE THIS</span>
                  <p>“Resolved customer enquiries and supported new team members during onboarding.”</p>
                </div>
                <small className="setup-coach-trust">Your facts stay yours. The AI won’t invent numbers or experience.</small>
              </div>
            </aside>
          </div>
        )}

        {session?.mode === "guided" && session.status === "draft_review" && draft && (
          <section className="setup-card setup-draft-card">
            <div className="setup-choice-heading">
              <span className="setup-card-eyebrow">YOUR FIRST DRAFT</span>
              <h2>Review and make it yours</h2>
              <p>We’ve used your answers to create a starting point. Review the draft and adjust the wording before approving it.</p>
            </div>
            <div className="setup-evidence-note"><span>✓</span> Generated from your answers. No experience or results have been added without evidence.</div>
            <details className="setup-evidence-details">
              <summary>See the notes used to build this draft</summary>
              <div>
                {[...draft.headline_evidence, ...draft.summary_evidence].map((quote, index) => (
                  <p key={`summary-${index}`}>“{quote}”</p>
                ))}
                {draft.skills.map((skill, index) => (
                  <p key={`skill-${index}`}><strong>{skill.name}:</strong> “{skill.evidence}”</p>
                ))}
                {draft.education.map((education, index) => (
                  <p key={`education-${index}`}><strong>Education:</strong> “{education.evidence}”</p>
                ))}
                {draft.projects.map((project, index) => (
                  <p key={`project-${index}`}><strong>{project.name}:</strong> “{project.evidence}”</p>
                ))}
                {draft.certifications.map((certification, index) => (
                  <p key={`certification-${index}`}><strong>{certification.name}:</strong> “{certification.evidence}”</p>
                ))}
              </div>
            </details>
            <label className="setup-field">
              CV headline
              <input
                onChange={(event) => setEditedDraft({ ...draft, headline: event.target.value })}
                value={draft.headline}
              />
            </label>
            <label className="setup-field">
              Professional summary
              <textarea
                onChange={(event) => setEditedDraft({ ...draft, summary: event.target.value })}
                rows={4}
                value={draft.summary}
              />
            </label>
            {draft.experience.length > 0 && (
              <div className="setup-draft-section">
                <h3>Experience</h3>
                {draft.experience.map((experience, experienceIndex) => (
                  <div className="setup-draft-entry" key={`${experience.title}-${experienceIndex}`}>
                    <div className="setup-draft-entry-head">
                      <strong>{experience.title}{experience.company ? ` · ${experience.company}` : ""}</strong>
                      <span>{experience.date_range}</span>
                    </div>
                    {experience.bullets.map((bullet, bulletIndex) => (
                      <label className="setup-field" key={`${bulletIndex}-${bullet.evidence}`}>
                        Experience detail
                        <textarea
                          onChange={(event) => setEditedDraft(updateBullet(
                            draft,
                            experienceIndex,
                            bulletIndex,
                            event.target.value,
                          ))}
                          rows={2}
                          value={bullet.text}
                        />
                        <small>Based on: “{bullet.evidence}”</small>
                      </label>
                    ))}
                  </div>
                ))}
              </div>
            )}
            {draft.education.length > 0 && (
              <div className="setup-draft-section">
                <h3>Education</h3>
                {draft.education.map((education, index) => (
                  <p className="setup-draft-summary" key={`${education.institution}-${index}`}>
                    <strong>{education.qualification}</strong>
                    {education.field_of_study && ` · ${education.field_of_study}`}
                    {education.institution && ` · ${education.institution}`}
                    {education.date_range && ` · ${education.date_range}`}
                  </p>
                ))}
              </div>
            )}
            {draft.projects.length > 0 && (
              <div className="setup-draft-section">
                <h3>Projects</h3>
                {draft.projects.map((project, index) => (
                  <p className="setup-draft-summary" key={`${project.name}-${index}`}>
                    <strong>{project.name}</strong>{project.role && ` · ${project.role}`}
                    {project.description && ` — ${project.description}`}
                  </p>
                ))}
              </div>
            )}
            {draft.certifications.length > 0 && (
              <div className="setup-draft-section">
                <h3>Certifications</h3>
                {draft.certifications.map((certification, index) => (
                  <p className="setup-draft-summary" key={`${certification.name}-${index}`}>
                    <strong>{certification.name}</strong>
                    {certification.issuer && ` · ${certification.issuer}`}
                  </p>
                ))}
              </div>
            )}
            <div className="setup-draft-section">
              <h3>Skills</h3>
              <div className="setup-skill-list">
                {draft.skills.map((skill, index) => (
                  <span key={`${skill.name}-${index}`}>{skill.name}</span>
                ))}
                {!draft.skills.length && <p className="setup-draft-summary">No skills were added. You can add them to your profile later.</p>}
              </div>
            </div>
            <div className="setup-card-footer">
              <span>You can update your profile at any time.</span>
              <button className="setup-button primary" disabled={busy} onClick={() => void finishGeneratedSetup()} type="button">
                {busy ? "Saving your profile…" : "Approve CV and finish"} <span aria-hidden="true">→</span>
              </button>
            </div>
          </section>
        )}

        <footer className="setup-footer">
          <span>Career Intelligence</span>
          <span>Your profile is yours. You stay in control.</span>
        </footer>
      </div>
    </main>
  );
}
