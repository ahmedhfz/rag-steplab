import { readFile } from "node:fs/promises";

import { expect, test } from "@playwright/test";

import { requireE2ECredentials, signIn, signOut } from "../support/auth";
import { installBrowserQualityGuards } from "../support/browser-quality";
import { generatedFixturePath } from "../support/fixture-path";

test("tek gerçek Docling + Gemini golden path kalıcı RAG lifecycle'ını doğrular", async ({ page }) => {
  test.setTimeout(25 * 60 * 1_000);
  const runId = process.env.E2E_RUN_ID ?? `${Date.now()}`;
  const fileName = `e2e-${runId}-rag-steplab-golden.pdf`;
  const pdf = await readFile(generatedFixturePath);

  await signIn(page, requireE2ECredentials());
  await page.goto("/documents");
  await expect(page.getByTestId("pdf-drop-zone")).toBeVisible();
  const quality = installBrowserQualityGuards(page);
  await page.getByLabel("Choose PDF", { exact: true }).setInputFiles({ name: fileName, mimeType: "application/pdf", buffer: pdf });
  await expect(page.getByRole("status").filter({ hasText: /Document added|already in your library/i })).toBeVisible();
  await page.getByTestId("documents-continue-action").click();

  // Upload sonrası document detail hydration kısa süre sonra parse aksiyonunu
  // enable eder; retry'da backend checkpoint'i zaten tamamlanmış olabilir.
  // The header action; the empty state offers the same Parse action until the first parse.
  const parseButton = page.getByTestId("parse-run-action").and(page.getByRole("button", { name: /^Parse$/ }));
  const reparsedDocumentButton = page.getByRole("button", { name: "Parse again", exact: true });
  const completedProgress = page.getByRole("progressbar", { name: /Progress 100%/ });
  await expect.poll(async () => {
    if ((await completedProgress.count()) > 0) return "completed";
    if ((await reparsedDocumentButton.count()) > 0) return "completed";
    if ((await parseButton.count()) === 0) return "hydrating";
    return (await parseButton.isEnabled()) ? "parse-ready" : "parse-disabled";
  }, { timeout: 60_000, message: "Parse action did not become ready after document hydration." }).toMatch(/^(completed|parse-ready)$/);
  const parseAlreadyCompleted = (await completedProgress.count()) > 0 || (await reparsedDocumentButton.count()) > 0;
  if (!parseAlreadyCompleted) {
    await parseButton.click();
    await expect(page.getByRole("progressbar")).toBeVisible();
    await expect(page.getByText(/Queued|Started|Reading document|Source loaded/).first()).toBeVisible();
    await expect(page.getByRole("progressbar", { name: /Progress 100%/ })).toBeVisible({ timeout: 15 * 60 * 1_000 });
  }
  await expect(page.getByText("ORBIT-731", { exact: false }).first()).toBeVisible();
  await page.getByRole("link", { name: "Continue to Chunking" }).click();

  await page.getByRole("button", { name: "Run chunking", exact: true }).click();
  await expect(page.getByText("ORBIT-731", { exact: false }).first()).toBeVisible({ timeout: 60_000 });
  await page.goto("/embeddings");
  const createEmbeddingsButton = page.getByRole("button", { name: "Create embeddings" });
  await expect(createEmbeddingsButton).toBeEnabled({ timeout: 60_000 });
  await createEmbeddingsButton.click();
  // Ayrıntılar yalnız embedding tamamlanınca çizilir; scale-to-zero worker soğuk başlayabilir.
  await page.getByTestId("embedding-details").locator("summary").click({ timeout: 3 * 60_000 });
  await expect(page.getByText("gemini-embedding-2", { exact: false }).first()).toBeVisible({ timeout: 2 * 60_000 });

  await page.goto("/playground");
  await page.getByLabel("Question").fill("What is the laboratory beacon code? Answer briefly.");
  await page.getByRole("button", { name: "Run experiment" }).click();
  await expect(page.getByRole("heading", { name: "Answer" })).toBeVisible({ timeout: 3 * 60_000 });
  await expect(page.getByTestId("playground-answer")).toBeVisible({ timeout: 3 * 60_000 });
  const citationChip = page.getByRole("button", { name: "Inspect source: C1" }).first();
  await expect(citationChip).toBeVisible();
  await citationChip.click();
  await expect(page.getByRole("dialog", { name: "Source inspector" })).toContainText("ORBIT-731");
  await page.getByRole("button", { name: "Close" }).click();

  await page.goto("/evaluation");
  // Belge yüklenince form yeniden kurulur; öncesinde yazılan alanlar silinir.
  const picker = page.getByTestId("source-picker-relevant-elements");
  const chooseSources = picker.getByRole("button", { name: /Choose sources/ });
  await expect(chooseSources).toBeVisible({ timeout: 60_000 });
  await page.getByLabel("Dataset name").fill(`e2e-${runId}-golden-dataset`);
  await page.getByLabel("Golden question").fill("What is the laboratory beacon code?");
  await chooseSources.click();
  await picker.getByRole("searchbox", { name: "Search sources" }).fill("ORBIT-731");
  await picker.getByRole("list", { name: "Parsed source elements" }).getByRole("button", { name: /ORBIT-731/ }).first().click();
  await page.getByLabel("Reference answer").fill("ORBIT-731");
  await page.getByRole("button", { name: "Create dataset" }).click();
  await page.getByRole("tab", { name: "Results" }).click();
  await expect(page.getByRole("button", { name: "Run evaluation" })).toBeEnabled();
  await page.getByRole("button", { name: "Run evaluation" }).click();
  await expect(page.getByText("Hit@K", { exact: true }).first()).toBeVisible({ timeout: 5 * 60_000 });
  // Aggregate metrics render before the individual case answer is hydrated.
  await expect(page.getByText("ORBIT-731", { exact: false }).first()).toBeVisible({ timeout: 5 * 60_000 });

  await page.reload();
  await expect(page.getByText("ORBIT-731", { exact: false }).first()).toBeVisible({ timeout: 5 * 60_000 });
  await signOut(page);
  await page.goto("/playground");
  await expect(page).toHaveURL(/\/login(?:\?|$)/);

  quality.assertClean();
});
