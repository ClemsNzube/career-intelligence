"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { ApiError, apiRequest } from "@/lib/api";

type IconName =
  | "grid"
  | "briefcase"
  | "sparkles"
  | "folder"
  | "user"
  | "settings"
  | "help"
  | "bell"
  | "arrow-up-right"
  | "arrow-right"
  | "chevron-right"
  | "map-pin"
  | "clock"
  | "bookmark"
  | "check"
  | "plus"
  | "log-out";

const iconPaths: Record<IconName, ReactNode> = {
  grid: <><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></>,
  briefcase: <><rect x="3" y="7" width="18" height="14" rx="2" /><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18M10 12v2h4v-2" /></>,
  sparkles: <><path d="m12 3 1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2L12 3Z" /><path d="m19 14 1.1 2.9L23 18l-2.9 1.1L19 22l-1.1-2.9L15 18l2.9-1.1L19 14ZM5 2l.8 2.2L8 5l-2.2.8L5 8l-.8-2.2L2 5l2.2-.8L5 2Z" /></>,
  folder: <><path d="M3 6a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6Z" /><path d="M3 9h18" /></>,
  user: <><circle cx="12" cy="8" r="4" /><path d="M5 21a7 7 0 0 1 14 0" /></>,
  settings: <><circle cx="12" cy="12" r="3" /><path d="m19.4 15 .1.1a1.7 1.7 0 0 1-2.4 2.4l-.1-.1a1.7 1.7 0 0 0-2.9 1.2v.2a1.7 1.7 0 0 1-3.4 0v-.2a1.7 1.7 0 0 0-2.9-1.2l-.1.1a1.7 1.7 0 0 1-2.4-2.4l.1-.1a1.7 1.7 0 0 0-1.2-2.9H4a1.7 1.7 0 0 1 0-3.4h.2a1.7 1.7 0 0 0 1.2-2.9l-.1-.1a1.7 1.7 0 0 1 2.4-2.4l.1.1a1.7 1.7 0 0 0 2.9-1.2V2a1.7 1.7 0 0 1 3.4 0v.2a1.7 1.7 0 0 0 2.9 1.2l.1-.1a1.7 1.7 0 0 1 2.4 2.4l-.1.1a1.7 1.7 0 0 0 1.2 2.9h.2a1.7 1.7 0 0 1 0 3.4h-.2a1.7 1.7 0 0 0-1.2 2.9Z" /></>,
  help: <><circle cx="12" cy="12" r="9" /><path d="M9.6 9a2.5 2.5 0 1 1 4.3 1.8c-1.1 1-1.9 1.3-1.9 2.7M12 17h.01" /></>,
  bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9ZM10 21h4" /></>,
  "arrow-up-right": <><path d="M7 17 17 7M7 7h10v10" /></>,
  "arrow-right": <><path d="M5 12h14M13 6l6 6-6 6" /></>,
  "chevron-right": <path d="m9 18 6-6-6-6" />,
  "map-pin": <><path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z" /><circle cx="12" cy="10" r="2.5" /></>,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
  bookmark: <path d="M6 4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v17l-6-4-6 4V4Z" />,
  check: <path d="m5 12 4 4L19 6" />,
  plus: <><path d="M12 5v14M5 12h14" /></>,
  "log-out": <><path d="M10 17l5-5-5-5M15 12H3" /><path d="M12 3h6a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6" /></>,
};

type Job = {
  id: number;
  title: string;
  company_name: string;
  location: string;
  work_type: string;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string;
};

type Recommendation = {
  rank: number;
  score: number;
  job: Job;
};

type RecommendationResponse = {
  count: number;
  results: Recommendation[];
};

type ApplicationStats = {
  total: number;
  saved: number;
  applied: number;
  interview: number;
  offer: number;
  rejected: number;
  withdrawn: number;
};

type JobApplication = {
  id: number;
  job: Job;
  status: string;
  updated_at: string;
};

type ApplicationDashboard = {
  stats: ApplicationStats;
  follow_ups: JobApplication[];
  applications: JobApplication[];
};

type CareerProfile = {
  related_name: string;
  bio: string;
  career_level: string;
  year_of_experience: number | null;
  preferred_locations: string[];
  preferred_work_type: string;
  skills: number[];
};

type Paginated<T> = {
  count: number;
  results: T[];
};

type MatchCardData = {
  id: number;
  initials: string;
  company: string;
  title: string;
  location: string;
  salary: string;
  score: string;
  tone: string;
};

function Icon({
  name,
  size = 18,
  className,
}: {
  name: IconName;
  size?: number;
  className?: string;
}) {
  return (
    <svg
      aria-hidden="true"
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {iconPaths[name]}
    </svg>
  );
}

const navigation: { label: string; href: string; icon: IconName }[] = [
  { label: "Dashboard", href: "#dashboard", icon: "grid" },
  { label: "Jobs", href: "#job-discovery", icon: "briefcase" },
  { label: "Recommendations", href: "#top-matches", icon: "sparkles" },
  { label: "Applications", href: "#applications", icon: "folder" },
  { label: "Profile", href: "#profile-progress", icon: "user" },
];

const statDefinitions = [
  { label: "Jobs saved", icon: "bookmark", tone: "blue" },
  { label: "Recommended", icon: "sparkles", tone: "violet" },
  { label: "Applications", icon: "briefcase", tone: "teal" },
  { label: "Interviews", icon: "user", tone: "amber" },
] as const;

function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <a className="brand" href="#dashboard" aria-label="Career Intelligence home">
      <span className="brand-mark">C</span>
      {!compact && (
        <span className="brand-copy">
          <strong>Career Intelligence</strong>
          <small>Find. Match. Apply. Succeed.</small>
        </span>
      )}
    </a>
  );
}

function Sidebar({
  username,
  initials,
  recommendationCount,
  onSignOut,
}: {
  username: string;
  initials: string;
  recommendationCount: number;
  onSignOut: () => void;
}) {
  return (
    <aside className="sidebar">
      <Brand />
      <div className="sidebar-label">WORKSPACE</div>
      <nav aria-label="Main navigation" className="sidebar-nav">
        {navigation.map((item, index) => (
          <a
            aria-label={item.label}
            className={`nav-link${index === 0 ? " active" : ""}`}
            href={item.href}
            key={item.label}
          >
            <Icon name={item.icon} size={17} />
            <span>{item.label}</span>
            {item.label === "Recommendations" && recommendationCount > 0 && (
              <span className="nav-count">{recommendationCount}</span>
            )}
          </a>
        ))}
      </nav>
      <div className="sidebar-spacer" />
      <div className="sidebar-bottom">
        <a className="nav-link" href="#settings" aria-label="Settings">
          <Icon name="settings" size={17} />
          <span>Settings</span>
        </a>
        <a className="nav-link" href="#help" aria-label="Help and support">
          <Icon name="help" size={17} />
          <span>Help & support</span>
        </a>
        <button
          aria-label="Sign out"
          className="nav-link signout-link"
          onClick={onSignOut}
          type="button"
        >
          <Icon name="log-out" size={17} />
          <span>Sign out</span>
        </button>
        <div className="sidebar-divider" />
        <div className="sidebar-user" role="group" aria-label={username}>
          <span className="avatar avatar-small">{initials}</span>
          <span className="sidebar-user-copy">
            <strong>{username}</strong>
            <small>Free plan</small>
          </span>
          <Icon name="chevron-right" size={16} className="user-chevron" />
        </div>
      </div>
    </aside>
  );
}

function SectionHeading({
  eyebrow,
  title,
  action,
  href,
}: {
  eyebrow?: string;
  title: string;
  action?: string;
  href?: string;
}) {
  return (
    <div className="section-heading">
      <div>
        {eyebrow && <span className="section-eyebrow">{eyebrow}</span>}
        <h2>{title}</h2>
      </div>
      {action && href && (
        <a className="text-link" href={href}>
          {action} <Icon name="arrow-right" size={15} />
        </a>
      )}
    </div>
  );
}

function StatCard({
  label,
  value,
  caption,
  icon,
  tone,
}: {
  label: string;
  value: string;
  caption: string;
  icon: IconName;
  tone: string;
}) {
  return (
    <article className="stat-card">
      <div className={`stat-icon ${tone}`}>
        <Icon name={icon} size={18} />
      </div>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      <div className="stat-caption">{caption}</div>
    </article>
  );
}

function MatchCard({ match }: { match: MatchCardData }) {
  return (
    <article className="match-card">
      <div className={`company-mark ${match.tone}`}>{match.initials}</div>
      <div className="match-copy">
        <span className="company-name">{match.company}</span>
        <h3>{match.title}</h3>
        <div className="match-meta">
          <span><Icon name="map-pin" size={13} />{match.location}</span>
          <span>{match.salary}</span>
        </div>
      </div>
      <div className="match-score">
        <strong>{match.score}</strong>
        <span>match</span>
      </div>
      <a className="match-arrow" href="#job-discovery" aria-label={`View ${match.title}`}>
        <Icon name="arrow-up-right" size={17} />
      </a>
    </article>
  );
}

function initialsFor(company: string): string {
  return company
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0] ?? "")
    .join("")
    .toUpperCase();
}

function salaryRange(job: Job): string {
  if (job.salary_min == null && job.salary_max == null) return "Salary not listed";
  const currency = job.salary_currency || "USD";
  const format = (amount: number) =>
    `${currency} ${amount.toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
  if (job.salary_min != null && job.salary_max != null) {
    return `${format(job.salary_min)} – ${format(job.salary_max)}`;
  }
  return format(job.salary_min ?? job.salary_max ?? 0);
}

function applicationTone(status: string): string {
  if (status === "interview" || status === "offer") return "teal";
  if (status === "applied") return "blue";
  if (status === "saved") return "amber";
  return "navy";
}

function formatStatus(status: string): string {
  return status.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  }).format(new Date(value));
}

export default function Home() {
  const router = useRouter();
  const { accessToken, user, isLoading, signOut } = useAuth();
  const [signOutError, setSignOutError] = useState<string | null>(null);

  useEffect(() => {
    if (!isLoading && !accessToken) router.replace("/login");
  }, [accessToken, isLoading, router]);

  const dashboardQuery = useQuery({
    queryKey: ["applications", "dashboard"],
    queryFn: () => {
      if (!accessToken) throw new Error("You need to sign in to load applications.");
      return apiRequest<ApplicationDashboard>("/applications/dashboard/", { accessToken });
    },
    enabled: Boolean(accessToken),
  });

  const recommendationsQuery = useQuery({
    queryKey: ["recommendations", "dashboard"],
    queryFn: () => {
      if (!accessToken) throw new Error("You need to sign in to load recommendations.");
      return apiRequest<RecommendationResponse>("/recommendations/?limit=3", { accessToken });
    },
    enabled: Boolean(accessToken),
  });

  const profileQuery = useQuery({
    queryKey: ["profiles", "dashboard"],
    queryFn: () => {
      if (!accessToken) throw new Error("You need to sign in to load your profile.");
      return apiRequest<Paginated<CareerProfile>>("/profiles/", { accessToken });
    },
    enabled: Boolean(accessToken),
  });

  useEffect(() => {
    if (profileQuery.data && profileQuery.data.results.length === 0) {
      router.replace("/setup");
    }
  }, [profileQuery.data, router]);

  if (isLoading || !accessToken) {
    return (
      <main className="auth-loading" aria-live="polite">
        <span className="brand-mark">C</span>
        <p>Loading your career dashboard…</p>
      </main>
    );
  }

  const dashboard = dashboardQuery.data;
  const stats = dashboard?.stats;
  const recommendationData = recommendationsQuery.data;
  const profile = profileQuery.data?.results[0];
  const displayName = user?.first_name || user?.username || "there";
  const userInitials = initialsFor(
    user?.first_name && user.last_name
      ? `${user.first_name} ${user.last_name}`
      : user?.username ?? "CI",
  );
  const profileFields = profile
    ? [
        Boolean(profile.related_name),
        Boolean(profile.bio),
        Boolean(profile.career_level),
        Boolean(profile.year_of_experience),
        profile.skills.length > 0,
      ]
    : [];
  const profileCompletion = profileFields.length
    ? Math.round((profileFields.filter(Boolean).length / profileFields.length) * 100)
    : 0;
  const matchCards: MatchCardData[] = (recommendationData?.results ?? []).map(({ score, job }) => ({
    id: job.id,
    initials: initialsFor(job.company_name),
    company: job.company_name,
    title: job.title,
    location: job.location || (job.work_type === "remote" ? "Remote" : "Location not listed"),
    salary: salaryRange(job),
    score: `${Math.round(score * 100)}%`,
    tone: ["blue", "indigo", "navy"][job.id % 3],
  }));
  const statCards = statDefinitions.map((stat) => {
    const values: Record<(typeof statDefinitions)[number]["label"], number | undefined> = {
      "Jobs saved": stats?.saved,
      Recommended: recommendationData?.count,
      Applications: stats?.total,
      Interviews: stats?.interview,
    };
    const captions: Record<(typeof statDefinitions)[number]["label"], string> = {
      "Jobs saved": "Saved opportunities",
      Recommended: "Matched to your profile",
      Applications: "Across all stages",
      Interviews: "Active interview stage",
    };
    const value = values[stat.label];
    return {
      ...stat,
      value: value == null ? "—" : String(value),
      caption: captions[stat.label],
    };
  });

  return (
    <div className="app-shell" id="dashboard">
      <Sidebar
        username={user?.username ?? "Candidate"}
        initials={userInitials}
        recommendationCount={recommendationData?.count ?? 0}
        onSignOut={() => {
          void signOut()
            .then(() => router.replace("/login"))
            .catch((error: unknown) => {
              setSignOutError(
                error instanceof Error ? error.message : "Could not sign out.",
              );
            });
        }}
      />
      <main className="main-content">
        <header className="topbar">
          <div className="mobile-brand"><Brand compact /></div>
          <div className="breadcrumb">
            <span>Workspace</span>
            <Icon name="chevron-right" size={14} />
            <strong>Dashboard</strong>
          </div>
          <div className="topbar-actions">
            <span className="preview-pill live-pill"><span /> Live data</span>
            <span className="icon-button" aria-hidden="true">
              <Icon name="bell" size={19} />
              <span className="notification-dot" />
            </span>
            <button
              aria-label="Sign out"
              className="icon-button topbar-signout"
              onClick={() => {
                void signOut()
                  .then(() => router.replace("/login"))
                  .catch((error: unknown) => {
                    setSignOutError(
                      error instanceof Error ? error.message : "Could not sign out.",
                    );
                  });
              }}
              type="button"
            >
              <Icon name="log-out" size={17} />
            </button>
            <span className="avatar">{userInitials}</span>
          </div>
        </header>

        <nav className="mobile-nav" aria-label="Mobile navigation">
          {navigation.map((item, index) => (
            <a className={index === 0 ? "active" : ""} href={item.href} key={item.label}>
              <Icon name={item.icon} size={16} /> {item.label}
            </a>
          ))}
        </nav>

        <div className="page-content">
          <section className="welcome-row">
            <div>
              <p className="date-line">YOUR CAREER OVERVIEW</p>
              <h1>Good morning, {displayName} <span className="wave">✦</span></h1>
              <p className="welcome-subtitle">Here&apos;s your career journey at a glance.</p>
            </div>
            <a className="primary-button" href="#job-discovery">
              <Icon name="plus" size={17} /> Explore jobs
            </a>
          </section>

          <div className="preview-note live-note" role="note">
            <span className="preview-note-mark">i</span>
            <p>Your dashboard is connected to your profile, recommendations, and application tracker.</p>
            <span className="preview-note-tag">SYNCED</span>
          </div>

          <section className="stats-grid" aria-label="Career overview">
            {statCards.map((stat) => <StatCard key={stat.label} {...stat} />)}
          </section>

          {dashboardQuery.isError && (
            <div className="query-error" role="alert">
              <span>
                Could not load application stats: {dashboardQuery.error.message}
              </span>
              <button type="button" onClick={() => void dashboardQuery.refetch()}>Retry</button>
            </div>
          )}
          {profileQuery.isError && (
            <div className="query-error" role="alert">
              Could not load your profile: {profileQuery.error.message}
              <button type="button" onClick={() => void profileQuery.refetch()}>Retry</button>
            </div>
          )}
          {signOutError && <div className="query-error" role="alert">{signOutError}</div>}

          <div className="dashboard-grid">
            <section className="panel matches-panel" id="top-matches">
              <SectionHeading
                eyebrow="CURATED FOR YOU"
                title="Your top matches"
                action="View all jobs"
                href="#job-discovery"
              />
              <div className="matches-list">
                {recommendationsQuery.isPending && (
                  <p className="empty-state">Loading your recommendations…</p>
                )}
                {recommendationsQuery.isError && (
                  <p className="empty-state" role="alert">
                    {recommendationsQuery.error instanceof ApiError
                    && recommendationsQuery.error.status === 404
                      ? "Add a career profile to see your job matches."
                      : `Could not load recommendations: ${recommendationsQuery.error.message}`}
                  </p>
                )}
                {!recommendationsQuery.isPending
                  && !recommendationsQuery.isError
                  && matchCards.length === 0 && (
                    <p className="empty-state">No recommendations yet. Check back after adding more profile details.</p>
                  )}
                {matchCards.map((match) => <MatchCard key={match.id} match={match} />)}
              </div>
              <a className="panel-footer-link" href="#job-discovery">
                Discover more opportunities <Icon name="arrow-right" size={15} />
              </a>
            </section>

            <section className="panel progress-panel" id="profile-progress">
              <SectionHeading eyebrow="YOUR PROFILE" title="Keep building momentum" />
              <div className="progress-ring-wrap">
                <div
                  className="progress-ring"
                  style={{
                    background: `conic-gradient(#4bc3a5 0 ${profileCompletion}%, #eaf2f3 ${profileCompletion}% 100%)`,
                  }}
                >
                  <div className="progress-ring-inner">
                    <strong>{profileCompletion}<span>%</span></strong>
                    <small>complete</small>
                  </div>
                </div>
              </div>
              <p className="progress-copy">
                {profile
                  ? "A complete profile helps us find opportunities that fit you."
                  : "Create your career profile to get more relevant matches."}
              </p>
              <div className="progress-divider" />
              <div className="next-step">
                <span className={`step-icon${profile ? "" : " pending"}`}>
                  <Icon name={profile ? "check" : "plus"} size={15} />
                </span>
                <span>
                  <strong>{profile ? "Profile basics" : "Create your profile"}</strong>
                  <small>{profile ? profile.related_name || "Add a professional headline" : "Add your career details"}</small>
                </span>
                {profile && <span className="step-done">Started</span>}
              </div>
              <div className="next-step">
                <span className="step-icon pending"><Icon name="plus" size={15} /></span>
                <span><strong>Add your experience</strong><small>Showcase your impact</small></span>
                <a href="#profile-progress" aria-label="Add experience"><Icon name="chevron-right" size={17} /></a>
              </div>
              <a className="secondary-button" href="#profile-progress">Complete your profile</a>
            </section>

            <section className="panel applications-panel" id="applications">
              <SectionHeading
                eyebrow="STAY ON TRACK"
                title="Recent applications"
                action="View tracker"
                href="#applications"
              />
              <div className="application-list">
                {dashboardQuery.isPending && (
                  <p className="empty-state">Loading your applications…</p>
                )}
                {!dashboardQuery.isPending && dashboard?.applications.length === 0 && (
                  <p className="empty-state">No applications tracked yet. Save a job to get started.</p>
                )}
                {dashboard?.applications.map((application) => {
                  const tone = applicationTone(application.status);
                  return (
                  <div className="application-row" key={application.id}>
                    <div className={`company-mark small ${tone}`}>{initialsFor(application.job.company_name)}</div>
                    <div className="application-copy">
                      <strong>{application.job.title}</strong>
                      <span>{application.job.company_name}</span>
                    </div>
                    <span className={`status-badge ${tone}`}>{formatStatus(application.status)}</span>
                    <span className="application-date">{formatDate(application.updated_at)}</span>
                    <a href="#applications" aria-label={`View ${application.job.company_name} application`}>
                      <Icon name="chevron-right" size={16} />
                    </a>
                  </div>
                  );
                })}
              </div>
              <div className="application-summary">
                <div><span className="summary-dot submitted" />Saved <strong>{stats?.saved ?? "—"}</strong></div>
                <div><span className="summary-dot interview" />Interview <strong>{stats?.interview ?? "—"}</strong></div>
                <div><span className="summary-dot review" />Offers <strong>{stats?.offer ?? "—"}</strong></div>
              </div>
            </section>

            <section className="panel activity-panel">
              <SectionHeading eyebrow="YOUR PROGRESS" title="Application pipeline" />
              <div className="activity-total">
                <strong>{stats?.total ?? "—"}</strong>
                <span>tracked applications</span>
              </div>
              <div className="bar-chart" aria-label="Application counts by status">
                {[
                  { label: "Saved", value: stats?.saved ?? 0 },
                  { label: "Applied", value: stats?.applied ?? 0 },
                  { label: "Interview", value: stats?.interview ?? 0 },
                  { label: "Offer", value: stats?.offer ?? 0 },
                ].map((stage) => (
                  <div className="bar-column" key={stage.label}>
                    <span
                      className={`bar${stage.value ? " current" : ""}`}
                      style={{
                        height: `${Math.max(
                          stage.value && stats?.total
                            ? (stage.value / stats.total) * 100
                            : 5,
                          5,
                        )}%`,
                      }}
                    />
                    <small>{stage.label}</small>
                  </div>
                ))}
              </div>
              <div className="activity-footnote"><Icon name="clock" size={14} /> Status counts update as you track applications</div>
            </section>

            <section className="opportunity-card" id="job-discovery">
              <div className="opportunity-decoration" aria-hidden="true"><span /><span /><span /></div>
              <span className="opportunity-icon"><Icon name="sparkles" size={17} /></span>
              <div>
                <span className="opportunity-eyebrow">A GOOD NEXT STEP</span>
                <h2>Make your next move count.</h2>
                <p>Explore roles selected around your skills, goals, and experience.</p>
              </div>
              <a href="#top-matches" aria-label="Explore recommended roles"><Icon name="arrow-right" size={19} /></a>
            </section>
          </div>

          <footer className="page-footer" id="settings">
            <span>Career Intelligence <span className="footer-dot">·</span> Your next chapter starts here.</span>
            <a id="help" href="#dashboard">Need a hand? We&apos;re here to help.</a>
          </footer>
        </div>
      </main>
    </div>
  );
}
