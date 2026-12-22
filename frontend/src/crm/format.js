export const money = value => new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", maximumFractionDigits: 0,
}).format(Number(value || 0));
export const today = () => new Intl.DateTimeFormat("sv-SE").format(new Date());
export const linkedJobForRequirement = (requirement, jobs) => {
  if (!requirement?.id || !Array.isArray(jobs)) return undefined;
  return jobs.find(job => job?.requirementId === requirement.id);
};
const nonNegativeCount = value => {
  const count = Number(value);
  return Number.isFinite(count) && count >= 0 ? count : 0;
};
export const progress = job => {
  const counts = job?.progress ?? {};
  const totalOpenings = nonNegativeCount(job?.openings);
  const hired = nonNegativeCount(counts.hired);
  return {
    applicants: nonNegativeCount(counts.applicants),
    interviews: nonNegativeCount(counts.interviews),
    offers: nonNegativeCount(counts.offers),
    hired,
    totalOpenings,
    filledOpenings: hired,
    remainingOpenings: Math.max(0, totalOpenings - hired),
  };
};
