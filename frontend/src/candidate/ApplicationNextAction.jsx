
import { useEffect, useState } from "react";
import { ArrowRightCircle, Clock, Info } from "lucide-react";
import Button from "./CandidateButton";

const closedStages = ["Hired", "Rejected", "Withdrawn"];

function getNextAction(application, exam, interviews, now) {
  const stage = application.stage;

  // 1. Handle completed and closed applications.
  switch (stage) {
    case "Hired":
      return {
        title: "Application completed",
        description:
          "Your application status is Hired. Check your notifications for further instructions.",
        action: "View notifications",
        to: "/candidate/notifications"
      };

    case "Rejected":
      return {
        title: "Application closed",
        description:
          "This application was not selected. You can explore other available opportunities.",
        action: "Browse jobs",
        to: "/candidate/browse"
      };

    case "Withdrawn":
      return {
        title: "Application withdrawn",
        description:
          "This application has been withdrawn. No further action is required.",
        action: "Browse jobs",
        to: "/candidate/browse"
      };
  }

 // 2. Check whether an exam is available.
const deadline = exam?.deadline
  ? Date.parse(exam.deadline)
  : null;

const expiresAt = exam?.expiresAt
  ? Date.parse(exam.expiresAt)
  : null;

const invitationExpired =
  expiresAt !== null && now >= expiresAt;

const examExpired =
  deadline !== null && now >= deadline;

const validExamDates =
  (deadline === null || Number.isFinite(deadline)) &&
  (expiresAt === null || Number.isFinite(expiresAt));

if (
  exam &&
  !exam.submitted &&
  !invitationExpired &&
  !examExpired &&
  validExamDates
) {
    return {
      title: deadline
        ? "Resume your exam"
        : "Complete your assigned exam",
      description:
        "Review the exam instructions and continue your assessment.",
      action: deadline ? "Resume exam" : "Open job exam",
      to: `/candidate/applications/${application.id}/exam`
    };
  }

  // 3. Check available interview actions.
  const upcomingInterview = interviews
    .filter(
      item =>
        ["Scheduled", "Rescheduled", "In Progress"]
          .includes(item.status) &&
        Date.parse(item.endsAt) > now
    )
    .sort(
      (a, b) =>
        Date.parse(a.startsAt) - Date.parse(b.startsAt)
    )[0];

  if (upcomingInterview) {
    return {
      title: "Prepare for your interview",
      description:
        "Review your interview schedule, instructions and available actions.",
      action: "View interview",
      to: `/candidate/interviews?application=${encodeURIComponent(application.id)}`
    };
  }

  // 4. Display the current application stage.
  switch (stage) {
    case "Applied":
      return {
        title: "Wait for application review",
        description:
          "Your application has been submitted. No immediate action is required."
      };

    case "Screening":
      if (exam?.submitted) {
        return {
          title: "Exam submitted",
          description:
            "Your assessment has been submitted. Wait for further updates."
        };
      }

      if (examExpired) {
        return {
          title: "Exam time ended",
          description:
            "The exam deadline has passed. Check for further application updates."
        };
      }

      if (invitationExpired) {
  return {
    title: "Exam invitation expired",
    description:
      "Your exam invitation has expired. Check your notifications for further updates.",
    action: "View notifications",
    to: "/candidate/notifications"
  };
}

      return {
        title: "Application under screening",
        description:
          "The recruitment team is reviewing your application."
      };

    case "Interview":
      return {
        title: "Check interview updates",
        description:
          "No active interview is shown in the available records. Check for further updates.",
        action: "View interviews",
        to: `/candidate/interviews?application=${encodeURIComponent(application.id)}`
      };

    case "Offer":
      return {
        title: "Check offer updates",
        description:
          "Your application has reached the Offer stage. Check your notifications for further instructions.",
        action: "View notifications",
        to: "/candidate/notifications"
      };

    default:
      return {
        title: "Check application updates",
        description:
          "Review your current application status for further information."
      };
  }
}

export default function ApplicationNextAction({
  application,
  exam,
  interviews = [],
  loading = false,
  error = false
}) {
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    const timer = setInterval(() => {
      setNow(Date.now());
    }, 1000);

    return () => clearInterval(timer);
  }, []);

  if (!application) return null;

  const closed = closedStages.includes(application.stage);

  const next = !closed && (loading || error)
    ? {
        title: loading
          ? "Checking available actions"
          : "Unable to check available actions",
        description: loading
          ? "Please wait while your application information loads."
          : "Use Refresh status to check the latest information."
      }
    : getNextAction(application, exam, interviews, now);

  const Icon = closed
    ? Info
    : next.action
      ? ArrowRightCircle
      : Clock;

  return (
    <section
      className="crm-panel candidate-next-action"
      aria-labelledby="candidate-next-action-title"
    >
      <div className="candidate-next-action-heading">
        <Icon size={22} aria-hidden="true" />

        <h2 id="candidate-next-action-title">
          {closed
            ? "Application outcome"
            : "Your Next Action"}
        </h2>
      </div>

      <h3>{next.title}</h3>

      <p>{next.description}</p>

      {next.action && (
        <div className="candidate-next-action-buttons">
          <Button to={next.to}>
            {next.action}
          </Button>
        </div>
      )}
    </section>
  );
}
