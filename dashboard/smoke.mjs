import { readFileSync } from "node:fs";
const httpCredentials = { username: "am", password: readFileSync(0, "utf8") };
import { chromium } from "playwright-core";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
const browser = await chromium.launch({ channel: "msedge", headless: true });
try {
  const p = await browser.newPage({ httpCredentials });
  p.setDefaultTimeout(8000);
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  const url = process.argv[2];
  for (let i = 0; i < 30; i++) {
    try {
      await p.goto(url);
      break;
    } catch {
      await p.waitForTimeout(500);
    }
  }
  const card = (job) => p.locator(".ci-review").filter({ hasText: "#" + job });
  await card(71).getByText("4/4 passed").waitFor();
  if (process.env.AM_CAPTURE_CI === "1") {
    await card(71).evaluate((node) => (node.hidden = true));
    await p
      .getByRole("region", { name: "CI proposals" })
      .screenshot({ path: "../reports/phase31/panel.png" });
    await card(71).evaluate((node) => (node.hidden = false));
  }
  p.once("dialog", (d) => d.dismiss());
  await card(71).getByText("Approve locally").click();
  await card(71).getByText("WAITING FOR APPROVAL").waitFor();
  for (const [job, button, status] of [
    [71, "Approve locally", "APPROVED"],
    [72, "Reject proposal", "REJECTED"],
  ]) {
    p.once("dialog", (d) => d.accept());
    await card(job).getByText(button).click();
    await card(job).getByText(status, { exact: true }).waitFor();
  }
  await p.reload();
  await card(71).getByText("APPROVED", { exact: true }).waitFor();
  await card(72).getByText("REJECTED", { exact: true }).waitFor();
  await p.getByText("Issue #42").click();
  await p.getByText("Inspect the subtraction operator.").waitFor();
  await p.getByText("Pending · 1").click();
  await p.getByText("Issue #42").waitFor({ state: "detached" });
  await p.getByText("PR #43").waitFor();
  await p.getByText("Pending · 1").click();
  await p.getByText("10/20", { exact: true }).waitFor();
  await p.getByText("Approvals · 1").click();
  await p.getByText(/Human review/).waitFor();
  await p.getByText(/Use automaintainer decide/).waitFor();
  await p.getByText(/Review all changes across 2/).waitFor();
  assert.equal(await p.locator("img").count(), 0);
  await p.getByText("Active · 1").click();
  p.once("dialog", (d) => d.accept());
  await p.getByText("Request cancellation").click();
  await p.getByText(/Cancellation requested for/).waitFor();
  await p.getByRole("heading", { name: "Cancellation requested" }).waitFor();
  await p.setViewportSize({ width: 375, height: 800 });
  assert(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  await p.goto(pathToFileURL("../arquitectura.html").href);
  await p.locator("#resumen").waitFor();
  const openTopic = async (id) => {
    await p.locator("#topic").selectOption(id);
    await p.locator("#" + id).waitFor();
  };
  for (const width of [1280, 375]) {
    await p.setViewportSize({ width, height: 800 });
    for (const id of await p
      .locator("#topic option")
      .evaluateAll((opts) => opts.map((o) => o.value))) {
      await openTopic(id);
      if (id === "release42") {
        const evidence = JSON.parse(
          readFileSync("../reports/phase42/validation.json", "utf8"),
        );
        assert.equal(
          await p.locator("#count42").textContent(),
          evidence.tests.passed + " pruebas superadas",
        );
        assert.equal(await p.locator("#checks42 .box").count(), 3);
        assert.equal(evidence.published, false);
        assert.equal(
          await p.locator("#release42 .cta").getAttribute("href"),
          "#demo",
        );
      }
      if (id === "repos41") {
        const { rows } = JSON.parse(
          readFileSync("../reports/phase41/validation.json", "utf8"),
        );
        assert.equal(await p.locator("#case41 option").count(), rows.length);
        for (const [index, row] of rows.entries()) {
          await p.locator("#case41").selectOption({ index });
          const status = await p.locator("#status41").textContent();
          assert.ok(status.startsWith(row.repository));
          assert.ok(status.endsWith("HTTP " + row.http));
          assert.ok(
            (await p.locator("#calls41").textContent()).endsWith(
              "· " + row.api_calls,
            ),
          );
        }
      }
      if (id === "retry40") {
        const trial = JSON.parse(
          readFileSync("../reports/phase40/validation.json", "utf8"),
        );
        const first = trial.failed_attempt;
        const rows = [
          first.baseline,
          first.candidate,
          trial.pytest_report.candidate,
        ];
        for (let index = 0; index < trial.cases; index++) {
          await p.locator("#case40").selectOption({ index });
          const lines = await p.locator("#rows40 p").allTextContents();
          assert.equal(lines.length, 3);
          rows.forEach((row, i) =>
            assert.ok(
              lines[i].endsWith(row[index] === "passed" ? "Pasa" : "Falla"),
            ),
          );
          assert.ok(lines[1].includes(first.expression));
          assert.ok(lines[2].includes(trial.replacement));
        }
      }
      if (id === "qa39") {
        const rows = JSON.parse(
          readFileSync("../reports/phase39/validation.json", "utf8"),
        );
        assert.equal(rows.length, 5);
        for (const [index, row] of rows.entries()) {
          await p.locator("#case39").selectOption({ index });
          assert.equal(
            await p.locator("#fix39").textContent(),
            row.replacement,
          );
          assert.equal(row.validation, "DOCKER_PYTEST");
          for (const [id, phase] of [
            ["before39", "baseline"],
            ["after39", "candidate"],
          ]) {
            const outcomes = row.pytest_report[phase].map((x) =>
              x === "passed" ? "Pasa" : "Falla",
            );
            assert.equal(
              await p.locator("#" + id).textContent(),
              outcomes.join(" · "),
            );
          }
        }
      }
      if (id === "expr38") {
        const trials = JSON.parse(
          readFileSync("../reports/phase38/validation.json", "utf8"),
        );
        for (const [index, row] of trials.entries()) {
          await p.locator("#case38").selectOption({ index });
          assert.equal(
            await p.locator("#after38").textContent(),
            row.replacement,
          );
          assert.equal(
            await p.locator("#score38").textContent(),
            `${row.cases - row.baseline_failures}/5 → 5/5 ejemplos correctos`,
          );
        }
      }
      if (id === "audit37") {
        const cases = JSON.parse(
          readFileSync("../reports/phase37/scope.json", "utf8"),
        );
        assert.equal(await p.locator("#cases37 li").count(), cases.length);
        const summary = p.locator("#audit37 summary");
        await summary.click();
        assert.equal(await p.locator("#cases37").isVisible(), false);
        await summary.click();
        assert.equal(await p.locator("#cases37").isVisible(), true);
      }
      if (id === "loops36") {
        const [sum, count] = JSON.parse(
          readFileSync("../reports/phase36/validation.json", "utf8"),
        ).trials;
        for (const [index, row] of sum.results.entries()) {
          await p.locator("#case36").selectOption({ index });
          assert.equal(
            await p.locator("#result36").textContent(),
            `Propuesta: ${row.after} € · Pedidos: ${count.results[index].after}`,
          );
          assert.equal(
            await p.locator("#before36").textContent(),
            `Antes: ${row.before} € · Pedidos: ${count.results[index].before}`,
          );
        }
        await p.locator("#case36").selectOption({ index: 1 });
        await p.locator("#step36").press("Home");
        for (const [amount, quantity] of [
          [0, 0],
          [10, 1],
          [22, 2],
          [32, 3],
        ]) {
          await p.locator("#step36").press("ArrowRight");
          assert.equal(
            await p.locator("#result36").textContent(),
            `Propuesta: ${amount} € · Pedidos: ${quantity}`,
          );
        }
      }
      if (id === "branches35") {
        const report = JSON.parse(
          readFileSync("../reports/phase35/validation.json", "utf8"),
        );
        assert.equal(report.results.length, 10);
        for (const [index, row] of report.results.entries()) {
          await p.locator("#case35").selectOption({ index });
          assert.equal(
            await p.locator("#result35").textContent(),
            `Antes: ${row.before} € · Propuesta: ${row.after} € · Esperado: ${row.expected} €`,
          );
        }
      }
      if (id === "rules34") {
        const report = JSON.parse(
          readFileSync("../reports/phase34/validation.json", "utf8"),
        );
        const cases = report.trials.flatMap((t) => t.results);
        assert.equal(cases.length, 14);
        const label = (v) => (v ? "sí" : "no");
        for (const [index, row] of cases.entries()) {
          await p.locator("#case34").selectOption({ index });
          assert.equal(
            await p.locator("#result34").textContent(),
            `Antes: ${label(row.original)} · Propuesta: ${label(row.proposed)} · Esperado: ${label(row.expected)}`,
          );
        }
      }
      if (id === "data33") {
        assert.equal(await p.locator("#case33 option").count(), 16);
        for (const [index, expected] of [
          [0, 'Antes: "Tea··" → Propuesta: "Tea"'],
          [5, "Antes: [3,1,4] → Propuesta: [1,3,4]"],
          [10, "Antes: válido → Propuesta: no válido"],
        ]) {
          await p.locator("#case33").selectOption({ index });
          assert.equal(await p.locator("#result33").textContent(), expected);
        }
      }
      if (id === "pytest32") {
        for (const [index, before, after] of [
          [0, "rechazado", "aceptado"],
          [1, "rechazado", "aceptado"],
          [2, "rechazado", "rechazado"],
          [3, "rechazado", "rechazado"],
          [4, "aceptado", "aceptado"],
        ]) {
          await p.locator("#case32").selectOption({ index });
          assert.equal(
            await p.locator("#result32").textContent(),
            `Antes: ${before} · Propuesta: ${after} · Esperado: ${after}`,
          );
        }
      }
      if (id === "batch24") {
        await p.locator("#batch24 details").evaluateAll((items) => {
          for (const item of items) item.open = true;
        });
        const order = p.locator("#result24");
        await p.locator("#qty24").press("Home");
        assert.match(await order.textContent(), /Propuesta · Pedido rechazado/);
        await p.locator("#qty24").press("ArrowRight");
        assert.match(
          await order.textContent(),
          /Propuesta · Subtotal 10 € · Descuento 15 %/,
        );
        await p.locator("#qty24").press("End");
        assert.match(
          await order.textContent(),
          /Propuesta · Subtotal 25 € · Descuento 15 %/,
        );
      }
      if (id === "python23") {
        await p.locator("#python23 details").evaluateAll((items) => {
          for (const item of items) item.open = true;
        });
        assert.equal(await p.locator("#python23 tbody tr:visible").count(), 15);
      }
      assert.equal(await p.locator("main > section:visible").count(), 1);
      const overflow = await p.evaluate(
        () => document.documentElement.scrollWidth - innerWidth,
      );
      assert(overflow <= 0, id + " overflow " + overflow);
    }
  }
  await p.locator('nav a[href="#demo"]').click();
  for (const [index, state] of [
    "COMPLETED",
    "COMPLETED",
    "NEEDS_CLARIFICATION",
    "REJECTED",
    "WAITING_FOR_APPROVAL",
  ].entries()) {
    await p.locator("#caseDemo").selectOption({ index });
    assert.equal(await p.locator("#exampleState").textContent(), state);
  }
  await openTopic("flujo");
  await p.locator("#flujo button").last().click();
  assert.match(
    await p.locator("#flujo output").textContent(),
    /WAITING_FOR_APPROVAL/,
  );
  await openTopic("lanzamiento");
  for (const index of [0, 1]) {
    await p.locator("#vista15").selectOption({ index });
    await p.locator("#foto15").scrollIntoViewIfNeeded();
    await p.locator("#foto15").evaluate((img) => img.decode());
    assert.match(
      await p.locator("#zoom15").getAttribute("href"),
      index ? /approval.png$/ : /monitor.png$/,
    );
  }
  await openTopic("indice16");
  const score = p.locator("#total16");
  assert.match(await score.textContent(), /0,4700$/);
  await p.locator("#lex16").press("End");
  await p.locator("#sem16").press("Home");
  assert.match(await score.textContent(), /0,1000$/);
  await openTopic("seguridad17");
  for (const [index, expected] of [
    "WAITING_FOR_APPROVAL",
    "WAITING_FOR_APPROVAL",
    "401",
    "INFRA_ERROR",
    "REJECTED",
  ].entries()) {
    await p.locator("#caso17").selectOption({ index });
    assert(
      (await p.locator("#respuesta17").textContent()).startsWith(expected),
    );
  }
  await openTopic("seguridad18");
  for (const [index, expected] of [
    "Dependencias",
    "Gitleaks",
    "Bandit",
    "CodeQL",
    "CycloneDX",
  ].entries()) {
    await p.locator("#caso18").selectOption({ index });
    assert(
      (await p.locator("#respuesta18").textContent()).startsWith(expected),
    );
  }
  await openTopic("panel");
  await openTopic("fases");
  await p.locator('#fases a[href="#rules34"]').first().click();
  await p.locator("#rules34").waitFor();
  await openTopic("review31");
  await p.locator("#review31 details summary").first().click();
  assert(
    await p.locator("#review31 img").evaluate((img) => img.naturalWidth > 0),
  );
  await openTopic("hook30");
  assert.match(await p.locator("#hook30").innerText(), /HTTP 200/);
  await p.locator("#hook30 details summary").first().click();
  assert.match(await p.locator("#hook30").innerText(), /DUPLICATE/);
  assert.match(await p.locator("#hook30").innerText(), /WAITING_FOR_APPROVAL/);
  await openTopic("repair29");
  assert.match(await p.locator("#repair29").innerText(), /NO_PROPOSAL/);
  await openTopic("actions28");
  assert.match(
    await p.locator("#actions28").innerText(),
    /FAILED[\s\S]*PASSED/,
  );
  await openTopic("ci27");
  assert.match(await p.locator("#ci27").innerText(), /NO_CHECKS/);
  await openTopic("audit26");
  assert.match(await p.locator("#audit26").innerText(), /MATCH · 0 escrituras/);
  await openTopic("draft25");
  await p.locator('#draft25 a[href$="/pull/3/files"]').waitFor();
  assert.match(await p.locator("#draft25").innerText(), /0 escrituras/);
  await openTopic("sandbox19");
  for (const [index, expected] of [3, 5, -3, 0].entries()) {
    await p.locator("#case19").selectOption({ index });
    assert(
      (await p.locator("#result19").textContent()).includes(
        "Con el parche: " + expected + " · Esperado: " + expected,
      ),
    );
  }
  await openTopic("panel");
  const popup = p.waitForEvent("popup");
  await p.locator("#panel a").evaluate((a, url) => (a.href = url), url);
  await p.locator("#panel a").click();
  const monitor = await popup;
  await monitor.getByText("10/20", { exact: true }).waitFor();
  assert.deepEqual(errors, []);
  console.log("Edge smoke passed");
} finally {
  await browser.close();
}
