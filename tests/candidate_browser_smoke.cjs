const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { setTimeout: wait } = require("node:timers/promises");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const base = process.env.HIREFLOW_BROWSER_URL;
const apiBase = process.env.HIREFLOW_BROWSER_API_URL || base;
const password = process.env.HIREFLOW_BROWSER_SECRET;
const mailbox = process.env.HIREFLOW_BROWSER_MAILBOX;
const applicant = "Browser Applicant";
const email = "browser-applicant@example.com";
const title = "Candidate Portal Engineer";
const errors = [];

async function member6Screenshot(page, filename) {
  const directory = process.env.HIREFLOW_MEMBER6_SCREENSHOTS;
  if (directory) {
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: path.join(directory, filename), fullPage: true });
  }
}

async function inbox(subject, recipient = email) {
  for (let index = 0; index < 100; index++) {
    const lines = fs.readFileSync(mailbox, "utf8").trim().split("\n").filter(Boolean);
    const message = lines.map(JSON.parse).find(item => item.to === recipient && item.subject === subject);
    if (message) return message.body;
    await wait(200);
  }
  throw new Error(`Test mailbox did not receive ${subject}`);
}

function pdf() {
  const parts = ["%PDF-1.4\n"];
  const offsets = [0];
  for (const [index, content] of ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] >>"].entries()) {
    offsets.push(parts.join("").length);
    parts.push(`${index + 1} 0 obj\n${content}\nendobj\n`);
  }
  const offset = parts.join("").length;
  parts.push(`xref\n0 4\n0000000000 65535 f \n${offsets.slice(1).map(x => String(x).padStart(10, "0") + " 00000 n \n").join("")}trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n${offset}\n%%EOF\n`);
  return Buffer.from(parts.join(""));
}

async function openPage(browser, viewport) {
  const page = await browser.newPage({ viewport });
  page.setDefaultTimeout(12000);
  page.on("pageerror", error => errors.push(error.message));
  page.on("response", response => {
    if (response.status() >= 500) errors.push(`${response.status()} ${new URL(response.url()).pathname}`);
  });
  return page;
}

const button = (page, name) => page.getByRole("button", { name, exact: true });
const link = (page, name) => page.getByRole("link", { name, exact: true });
const heading = (page, name) => page.getByRole("heading", { name, exact: true, level: 1 });

async function resumeUrl(anchor) {
  const url = new URL(await anchor.getAttribute("href"), base);
  assert.equal(url.origin, apiBase);
  return url;
}

async function verifyDownload(page, label) {
  const anchor = link(page, label);
  const url = await resumeUrl(anchor);
  const [download] = await Promise.all([page.waitForEvent("download"), anchor.click()]);
  assert.equal(download.url(), url.href);
  assert.equal(download.suggestedFilename(), "resume.pdf");
  assert.deepEqual(fs.readFileSync(await download.path()), pdf());
}

async function signIn(page, address) {
  await page.getByLabel("Email", { exact: true }).fill(address);
  await page.getByLabel("Password", { exact: true }).fill(password);
  const logged = page.waitForResponse(response => response.url() === apiBase + "/api/auth/login" && response.request().method() === "POST");
  await button(page, "Sign in").click();
  assert.equal((await logged).status(), 200);
}

async function verifyInvitations(browser) {
  const admin = await openPage(browser, { width: 1280, height: 820 });
  await admin.goto(base + "/login");
  await signIn(admin, "browser-admin@example.com");
  await link(admin, "User Management").click();
  for (const method of ["direct", "paste-link", "paste-code"]) {
    const recipient = `browser-invite-${method}@example.com`;
    await button(admin, "Invite user").click();
    await admin.getByLabel("Name", { exact: true }).fill(`Browser Invitee ${method}`);
    await admin.getByLabel("Email", { exact: true }).fill(recipient);
    await admin.locator('select[name="role"]').selectOption("RECRUITER");
    await button(admin, "Send invitation").click();
    await admin.getByRole("row").filter({ hasText: recipient }).waitFor();
    const invitation = (await inbox("Register your HireFlow account", recipient)).split(/\s+/)[1];
    const url = new URL(invitation);
    assert.equal(url.origin, base);
    assert.equal(url.pathname, "/register");
    assert.equal(url.search, "");
    assert.match(url.hash, /^#token=[\w-]+$/);

    const invitee = await openPage(browser, { width: 1280, height: 820 });
    await invitee.goto(method === "direct" ? invitation : base + "/register");
    if (method !== "direct") {
      const code = new URLSearchParams(url.hash.slice(1)).get("token");
      await invitee.getByLabel("Invitation link or code").fill(method === "paste-link" ? invitation : code);
    }
    await invitee.getByLabel("Password", { exact: true }).fill(password);
    await invitee.getByLabel("Confirm password", { exact: true }).fill(password);
    const registered = invitee.waitForResponse(response => response.url() === apiBase + "/api/auth/register" && response.request().method() === "POST");
    await button(invitee, "Register").click();
    assert.equal((await registered).status(), 204);
    await heading(invitee, "Sign in to HireFlow").waitFor();
    assert.equal(new URL(invitee.url()).hash, "");
    await signIn(invitee, recipient);
    await heading(invitee, "Recruitment Dashboard").waitFor();
    await invitee.reload();
    await heading(invitee, "Recruitment Dashboard").waitFor();
    assert.equal(await link(invitee, "User Management").count(), 0);
    await invitee.close();
  }
  await admin.close();
  console.log("Chromium passed: admin invitations, direct link and pasted link or code registration, invited login and persistent recruiter dashboard access.");
}

async function verify(browser) {
  const recruiter = await openPage(browser, { width: 1280, height: 820 });
  await recruiter.goto(base + "/login");
  await signIn(recruiter, "browser-recruiter@example.com");
  await heading(recruiter, "Recruitment Dashboard").waitFor();
  await recruiter.getByRole("heading", { name: "Applications by stage" }).waitFor();
  await link(recruiter, "Jobs").click();
  await button(recruiter, "Add job").click();
  await recruiter.getByLabel("Job title *", { exact: true }).fill(title);
  await recruiter.locator('select[name="companyId"]').selectOption({ label: "Browser Careers Company" });
  await recruiter.locator('select[name="status"]').selectOption("Active");
  await recruiter.getByLabel("Location", { exact: true }).fill("Hyderabad");
  await recruiter.locator('select[name="employment"]').selectOption("Full-time");
  await recruiter.getByLabel("Job description", { exact: true }).fill("Design and build an accessible hiring platform.");
  await recruiter.getByLabel("Required qualification", { exact: true }).fill("BSc");
  await recruiter.locator('textarea[name="skills"]').fill("React, PostgreSQL");
  await recruiter.locator('input[name="experienceMin"]').fill("2");
  await button(recruiter, "Save job").click();
  await link(recruiter, "Public preview").click();
  await heading(recruiter, title).waitFor();
  await link(recruiter, "Back to job").click();
  await button(recruiter, "Publish Job").click();
  const publicLink = link(recruiter, "Open public job");
  await publicLink.waitFor();
  const publicPath = await publicLink.getAttribute("href");
  assert.ok(publicPath.startsWith("/careers/jobs/"));

  const candidate = await openPage(browser, { width: 390, height: 844 });
  await candidate.goto(base + "/careers");
  await heading(candidate, "Find your next role").waitFor();
  const filteredJobs = candidate.waitForResponse(response => new URL(response.url()).pathname === "/api/candidate/jobs" &&
    new URL(response.url()).searchParams.get("location") === "Hyd");
  await candidate.getByLabel("Location", { exact: true }).fill("Hyd");
  assert.equal((await filteredJobs).status(), 200);
  await link(candidate, "View details").click();
  await heading(candidate, title).waitFor();
  await link(candidate, "Apply now").click();
  await link(candidate, "Register").click();
  await candidate.getByLabel("Full name").fill(applicant);
  await candidate.getByLabel("Email").fill(email);
  await button(candidate, "Register").click();
  const verification = (await inbox("Register your HireFlow account")).match(/https?:\/\/\S+\/candidate\/verify\?job=[\da-f-]+#token=[\w-]+/)[0];
  await candidate.goto(verification);
  await candidate.getByLabel("Password", { exact: true }).fill(password);
  await candidate.getByLabel("Confirm password", { exact: true }).fill(password);
  await button(candidate, "Register").click();
  await heading(candidate, "Candidate sign in").waitFor();
  await signIn(candidate, email);
  await heading(candidate, `Apply for ${title}`).waitFor();
  await candidate.setViewportSize({ width: 1280, height: 820 });
  await link(candidate, "Dashboard").click();
  await heading(candidate, "Dashboard").waitFor();
  assert.match(await candidate.getByRole("navigation", { name: "Breadcrumb" }).textContent(), /Candidate\s*\/\s*Dashboard/);
  await candidate.getByRole("progressbar", { name: "Profile completion" }).waitFor();
  await link(candidate, "My Profile").click();
  await candidate.getByLabel("Mobile number").fill("555-555-0100");
  await candidate.getByLabel("Current location").fill("Hyderabad");
  await candidate.locator('input[name="qualification"]').fill("BSc");
  await candidate.locator('input[name="graduationYear"]').fill("2022");
  await candidate.locator('input[name="experience"]').fill("3");
  await candidate.locator('select[name="employmentStatus"]').selectOption("Employed");
  await candidate.locator('select[name="availability"]').selectOption("Available");
  for (const skill of ["React", "PostgreSQL"]) {
    await candidate.getByLabel("Add a skill").fill(skill);
    await button(candidate, "Add skill").click();
  }
  await candidate.getByLabel("Professional summary").fill("I build hiring tools.");
  await candidate.locator('textarea[name="workExperience"]').fill("Three years building software.");
  await button(candidate, "Save profile").click();
  await candidate.getByText("Profile saved.").waitFor();
  await link(candidate, "My Resume").click();
  await candidate.getByLabel("PDF or DOCX").setInputFiles({ name: "resume.pdf", mimeType: "application/pdf", buffer: pdf() });
  await button(candidate, "Upload resume").click();
  await candidate.getByText("resume.pdf", { exact: true }).waitFor();
  await candidate.getByText("Resume parsing · Unreadable", { exact: true }).click();
  await candidate.getByLabel("Name", { exact: true }).fill(applicant);
  await candidate.getByLabel("Skills (comma separated)").fill("React, PostgreSQL");
  await button(candidate, "Save extraction review").click();
  await candidate.getByText("Extracted information reviewed.").waitFor();
  await member6Screenshot(candidate, "candidate-resume-review.png");
  await verifyDownload(candidate, "Download");
  const preview = await candidate.request.get((await resumeUrl(link(candidate, "Preview PDF"))).href);
  assert.equal(preview.status(), 200);
  assert.match(preview.headers()["content-disposition"], /^inline;/);
  assert.deepEqual(await preview.body(), pdf());
  await candidate.goto(base + publicPath);
  await link(candidate, "Apply now").click();
  await candidate.getByLabel("Cover letter (optional)").fill("I would like to join your team.");
  await candidate.getByRole("checkbox", { name: /Share this application/ }).check();
  await button(candidate, "Submit application").click();
  await candidate.getByText("Application submitted.").waitFor();
  const applicationPath = new URL(candidate.url()).pathname;
  await verifyDownload(candidate, "Download submitted resume");
  await inbox("HireFlow application received");

  await link(recruiter, "Candidates").click();
  await button(recruiter, applicant).waitFor();
  await recruiter.getByLabel("Compare by job").selectOption({ label: title });
  await recruiter.getByLabel("Availability", { exact: true }).selectOption("Available");
  const candidateRow = recruiter.getByRole("row").filter({ hasText: applicant });
  await candidateRow.getByText("100%", { exact: true }).waitFor();
  await member6Screenshot(recruiter, "candidate-directory.png");
  await button(recruiter, applicant).click();
  await recruiter.getByText("100% match", { exact: true }).waitFor();
  await recruiter.getByRole("heading", { name: "Application history" }).waitFor();
  await recruiter.getByText("Resume parsing · Unreadable · Reviewed", { exact: true }).waitFor();
  await member6Screenshot(recruiter, "candidate-details.png");
  await recruiter.getByLabel("Upload resume or document").setInputFiles({ name: "staff-resume.pdf", mimeType: "application/pdf", buffer: pdf() });
  await button(recruiter, "Upload document").click();
  await recruiter.getByText("Document uploaded successfully.").waitFor();
  await recruiter.getByText("staff-resume.pdf", { exact: true }).waitFor();
  assert.equal((await (await candidate.request.get(apiBase + "/api/candidate/resume")).json()).fileName, "resume.pdf");
  await link(recruiter, "Applications").click();
  await button(recruiter, applicant).click();
  await verifyDownload(recruiter, "Download submitted resume");
  await recruiter.getByRole("combobox", { name: `Stage for ${applicant}` }).first().selectOption("Interview");
  await recruiter.getByText("Application stage saved.").waitFor();
  await candidate.reload();
  await candidate.getByText("Interview", { exact: true }).first().waitFor();
  await link(recruiter, "Interviews").click();
  await button(recruiter, "Add interview").click();
  await recruiter.getByLabel("Find application").fill(applicant);
  await recruiter.locator('select[name="applicationId"]').selectOption({ label: applicant });
  await recruiter.locator('select[name="interviewerId"]').selectOption({ label: "Browser Recruiter" });
  const date = new Date(Date.now() + 3 * 86400000).toISOString().slice(0, 10);
  await recruiter.locator('input[name="startsAt"]').fill(`${date}T10:00`);
  await recruiter.locator('input[name="endsAt"]').fill(`${date}T11:00`);
  await recruiter.getByLabel("Location or meeting link").fill("https://example.com/interview");
  await recruiter.getByLabel("Instructions shared with the candidate").fill("Bring a sample of your work.");
  await recruiter.getByLabel("Notes", { exact: true }).fill("Private recruiter note");
  await button(recruiter, "Save interview").click();
  await recruiter.getByText("Interview saved.").waitFor();
  await link(candidate, "Interviews").click();
  await candidate.locator("summary").filter({ hasText: "View details" }).click();
  await candidate.getByText("Bring a sample of your work.").waitFor();
  assert.equal(await candidate.getByText("Private recruiter note").count(), 0);
  await inbox("HireFlow interview update");
  await link(candidate, "Notifications").click();
  await candidate.getByText(/interview for Candidate Portal Engineer was scheduled/).waitFor();
  await button(candidate, "Mark all as read").click();
  await candidate.getByRole("link", { name: "Notifications (0 unread)" }).waitFor();
  await candidate.goto(base + applicationPath);
  await heading(candidate, title).waitFor();
  await candidate.goto(base + "/ats/users");
  await heading(candidate, "Dashboard").waitFor();
  assert.match(candidate.url(), /\/candidate\/dashboard$/);
  await button(candidate, "Sign out").click();
  await heading(candidate, "Candidate sign in").waitFor();
  await button(recruiter, "Sign out").click();
  await heading(recruiter, "Sign in to HireFlow").waitFor();

  const admin = await openPage(browser, { width: 1280, height: 820 });
  await admin.goto(base + "/login");
  await signIn(admin, "browser-admin@example.com");
  await heading(admin, "Recruitment Dashboard").waitFor();
  await admin.getByRole("heading", { name: "Applications by stage" }).waitFor();
  await link(admin, "User Management").click();
  const account = admin.getByRole("row").filter({ hasText: email });
  await button(account, "Edit access").click();
  const modal = admin.getByRole("dialog", { name: "Edit access" });
  assert.equal(await modal.getByLabel("Role").inputValue(), "CANDIDATE");
  const sidebar = admin.getByRole("navigation", { name: "ATS navigation" });
  for (const label of ["Workspace", "Recruitment", "Administration"]) {
    assert.equal(await sidebar.getByText(label, { exact: true }).evaluate(node => getComputedStyle(node).fontSize), "13px");
  }
  await admin.clock.install();
  await admin.clock.pauseAt(new Date(Date.now() + 1000));
  assert.ok(await modal.getByRole("radio", { name: "Active", exact: true }).isChecked());
  await modal.getByRole("radio", { name: "Inactive", exact: true }).check();
  await button(modal, "Save Access").click();
  await account.getByText("Inactive", { exact: true }).waitFor();
  const updated = admin.getByText("Access updated.", { exact: true });
  await updated.waitFor();
  await admin.clock.runFor(5999);
  assert.ok(await updated.isVisible());
  await admin.clock.runFor(1);
  await updated.waitFor({ state: "hidden" });
  await button(account, "Edit access").click();
  assert.ok(await modal.getByRole("radio", { name: "Inactive", exact: true }).isChecked());
  await button(modal, "Delete User").click();
  const confirmation = admin.getByRole("dialog", { name: "Delete user", exact: true });
  assert.ok(await confirmation.getByText(applicant, { exact: true }).isVisible());
  await button(confirmation, "Cancel").click();
  await button(modal, "Delete User").click();
  await button(confirmation, "Delete").click();
  await account.waitFor({ state: "hidden" });
  const deleted = admin.getByText("User deleted.", { exact: true });
  await deleted.waitFor();
  await admin.clock.runFor(6000);
  await deleted.waitFor({ state: "hidden" });
  await link(admin, "Switch to CRM").click();
  await admin.getByRole("navigation", { name: "CRM navigation" }).waitFor();
  await heading(admin, "CRM Overview").waitFor();
  await button(admin, "Sign out").click();
  await heading(admin, "Sign in to HireFlow").waitFor();
  for (const [key, role, workspace] of [["super", "Super Admin", "ATS"], ["manager", "Hiring Manager", "ATS"], ["crm", "CRM User", "CRM"]]) {
    const page = await openPage(browser, { width: 1200, height: 800 });
    await page.goto(base + "/login");
    await signIn(page, `browser-${key}@example.com`);
    await page.getByRole("navigation", { name: `${workspace} navigation` }).waitFor();
    assert.ok((await page.getByRole("navigation", { name: "Breadcrumb" }).textContent()).includes(role));
    if (workspace === "ATS") {
      await heading(page, "Recruitment Dashboard").waitFor();
      await page.getByRole("heading", { name: "Applications by stage" }).waitFor();
    } else {
      await heading(page, "CRM Overview").waitFor();
      await page.getByRole("heading", { name: "Deal pipeline" }).waitFor();
    }
    await button(page, "Sign out").click();
    await heading(page, "Sign in to HireFlow").waitFor();
    await page.close();
  }
  assert.deepEqual(errors, []);
  console.log("Chromium passed: recruitment workflow, captured mail, all roles, ATS sidebar headings, and disposable user deactivation, deletion and six-second notices.");
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    await verifyInvitations(browser);
    await verify(browser);
  }
  finally { await browser.close(); }
})().catch(error => {
  console.error(String(error.stack ?? error).replaceAll(password, "[redacted]"));
  process.exitCode = 1;
});
