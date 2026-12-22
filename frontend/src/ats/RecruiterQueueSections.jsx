import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../session";
import { formatAtsDate } from "./hrState";

function getItems(response) {
  return response?.items ?? response?.results ?? [];
}

async function fetchAllPages(path, signal) {
  const records = [];

  for (let page = 1; page <= 100; page += 1) {
    const response = await api(`${path}?page=${page}&sort=newest`, { signal });
    const items = getItems(response);

    records.push(...items);

    const pageSize = response?.pageSize ?? 25;
    const total = response?.total;

    if (
      !items.length ||
      items.length < pageSize ||
      (Number.isFinite(total) && records.length >= total)
    ) {
      break;
    }
  }

  return records;
}

function candidateName(record) {
  return record?.candidateName ??
    record?.candidate?.name ??
    record?.name ??
    "Candidate";
}

function jobName(record) {
  return record?.jobTitle ??
    record?.job?.name ??
    record?.jobName ??
    "Job not specified";
}

function QueueTable({ title, description, records, type, user }) {
  return (
    <section className="crm-panel ats-history">
      <div className="crm-panel-head">
        <div>
          <h2>{title}</h2>
          <p>{description}</p>
        </div>
        <strong>{records.length}</strong>
      </div>

      <div className="crm-table-wrap">
        <table>
          <thead>
            <tr>
              <th>Candidate</th>
              <th>Job</th>
              {type === "feedback" && <th>Interview date</th>}
              <th>Why this appears</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {records.map(record => (
              <tr key={record.id}>
                <td>{candidateName(record)}</td>
                <td>{jobName(record)}</td>
                {type === "feedback" && (
                  <td>
                    {record.endsAt || record.completedAt
                      ? formatAtsDate(record.endsAt ?? record.completedAt, user)
                      : "—"}
                  </td>
                )}
                <td>
                  {type === "pending"
                    ? "Exam invitation is active; submission is pending."
                    : type === "results"
                      ? "Exam result is available; review is pending."
                      : "Interview is completed; feedback is not submitted."}
                </td>
                <td>
                  <Link
                    to={type === "feedback"
                      ? `/ats/interviews?record=${encodeURIComponent(record.id)}`
                      : `/ats/applications?application=${encodeURIComponent(record.id)}`}
                  >
                    View details
                  </Link>
                </td>
              </tr>
            ))}

            {!records.length && (
              <tr>
                <td colSpan={type === "feedback" ? 5 : 4}>
                  No records in this queue.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function hasSubmittedFeedback(record) {
  return Boolean(record.submittedEvaluation) ||
    record.evaluation?.submitted === true ||
    record.feedbackSubmitted === true ||
    (typeof record.feedback === "string" && record.feedback.trim().length > 0);
}

export default function RecruiterQueueSections({ type }) {
  const { user } = useAuth();

  const [records, setRecords] = useState({
    pending: [],
    results: [],
    feedback: [],
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      setLoading(true);
      setError(null);

      try {
        if (type === "applications") {
          const applications = await fetchAllPages(
            "/api/ats/applications",
            controller.signal
          );

          const pending = [];
          const results = [];

          for (let start = 0; start < applications.length; start += 6) {
            const batch = applications.slice(start, start + 6);

            await Promise.all(batch.map(async application => {
              if (!application.id) return;

              const id = encodeURIComponent(application.id);

              try {
                const detail = await api(
                  `/api/ats/screening/applications/${id}`,
                  { signal: controller.signal }
                );

                const screening = detail?.screening ?? detail?.data?.screening;
                if (!screening?.invitedUntil) return;

                try {
                  const result = await api(
                    `/api/ats/screening/applications/${id}/results`,
                    { signal: controller.signal }
                  );

                  if (result?.review == null) {
                    results.push(application);
                  }
                } catch (requestError) {
                  if (requestError.status === 409) {
                    const invitationExpiry = Date.parse(screening.invitedUntil);
                    const examDeadline = Date.parse(screening.deadline);
                    const now = Date.now();

                    const invitationActive =
                      Number.isFinite(invitationExpiry) && invitationExpiry > now;
                    const examInProgress =
                      Number.isFinite(examDeadline) && examDeadline > now;

                    if (invitationActive || examInProgress) {
                      pending.push(application);
                    }
                    return;
                  }

                  if (requestError.status === 404) return;
                  throw requestError;
                }
              } catch (requestError) {
                if (requestError.status === 404) return;
                throw requestError;
              }
            }));
          }

          if (!controller.signal.aborted) {
            setRecords(previous => ({
              ...previous,
              pending,
              results,
            }));
          }
        } else if (type === "interviews") {
          const interviews = await fetchAllPages(
            "/api/ats/interviews/",
            controller.signal
          );

          // Temporary 24-hour overdue rule.
         // Confirm the final threshold with the recruitment team.
        const OVERDUE_FEEDBACK_HOURS = 24;

        const feedback = interviews.filter(record => {
        const completed =
        String(record.status ?? "").toLowerCase() === "completed";

        const interviewEnd = Date.parse(record.endsAt);
        const overdueBefore =
        Date.now() - OVERDUE_FEEDBACK_HOURS * 60 * 60 * 1000;

  return (
    completed &&
    !hasSubmittedFeedback(record) &&
    Number.isFinite(interviewEnd) &&
    interviewEnd < overdueBefore
  );
});

          if (!controller.signal.aborted) {
            setRecords(previous => ({
              ...previous,
              feedback,
            }));
          }
        }
      } catch (requestError) {
        if (!controller.signal.aborted) {
          setError(requestError);
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    load();

    return () => controller.abort();
  }, [type, refreshKey]);

  return (
    <div className="ats-history">
      <div className="crm-actions">
        <strong>Recruiter work queues</strong>
        <button
          type="button"
          className="crm-secondary"
          onClick={() => setRefreshKey(value => value + 1)}
          disabled={loading}
        >
          Refresh queues
        </button>
      </div>

      {loading && <p role="status">Loading recruiter queues…</p>}

      {error && (
        <div className="crm-panel" role="alert">
          <p>{error.message || "Unable to load recruiter queues."}</p>
          <button type="button" onClick={() => setRefreshKey(value => value + 1)}>
            Try again
          </button>
        </div>
      )}

      {!loading && !error && type === "applications" && (
        <>
          <QueueTable
            title="Pending Exams"
            description="Invited candidates waiting to complete their exams."
            records={records.pending}
            type="pending"
            user={user}
          />
          <QueueTable
            title="Exam Results Awaiting Review"
            description="Available exam results without a review decision."
            records={records.results}
            type="results"
            user={user}
          />
        </>
      )}

      {!loading && !error && type === "interviews" && (
        <QueueTable
          title="Overdue Interview Feedback"
          description="Completed interviews more than 24 hours past their scheduled end time without submitted feedback. Temporary rule pending team confirmation."
          records={records.feedback}
          type="feedback"
          user={user}
        />
      )}
    </div>
  );
}
