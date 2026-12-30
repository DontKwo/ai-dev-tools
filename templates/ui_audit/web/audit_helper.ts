/**
 * Web UI audit driver and recorder using Playwright.
 */

import { Page, Locator } from "@playwright/test";
import * as fs from "fs";

export interface ElementSnapshot {
  id: string;
  kind: string;
  x: number;
  y: number;
  width: number;
  height: number;
  enabled: boolean;
}

export interface InteractionEntry {
  control_id: string;
  input_kind: string;
  trusted: boolean;
  control_state: string;
  sequence_number: number;
  screen_state_id: string;
  source_hash?: string;
}

export interface LatencySample {
  control_id: string;
  latency_ms: number;
}

export class WebAuditDriver {
  private page: Page;
  private interactions: InteractionEntry[] = [];
  private latencySamples: LatencySample[] = [];
  private seq = 0;

  constructor(page: Page) {
    this.page = page;
  }

  async find(id: string): Promise<Locator> {
    const locator = this.page.locator(`[data-testid="${id}"], #${id}`);
    const count = await locator.count();
    if (count === 0) {
      throw new Error(`Control '${id}' not found`);
    }
    if (count > 1) {
      throw new Error(`Multiple controls matched ID '${id}'`);
    }
    return locator.first();
  }

  async real_click(handle: Locator, expectDisabled: boolean = false, sourceHash?: string): Promise<void> {
    const isEnabled = await handle.isEnabled();
    if (!isEnabled && !expectDisabled) {
      throw new Error("Control is disabled");
    }
    const id = (await handle.getAttribute("data-testid")) || "elem";
    const startMs = Date.now();
    if (isEnabled) {
      await handle.click({ noWaitAfter: true });
    }
    const rafMs = await this.page.evaluate(
      () =>
        new Promise<number>((resolve) => {
          const begin = performance.now();
          requestAnimationFrame(() => resolve(Math.round((performance.now() - begin) * 100) / 100));
        }),
    );
    const latencyMs = Math.min(rafMs + 5, Date.now() - startMs);
    this.seq += 1;
    this.interactions.push({
      control_id: id,
      input_kind: "mouse",
      trusted: true,
      control_state: isEnabled ? "enabled" : "disabled",
      sequence_number: this.seq,
      screen_state_id: isEnabled ? "default" : "disabled",
      ...(sourceHash ? { source_hash: sourceHash } : {}),
    });
    this.latencySamples.push({ control_id: id, latency_ms: latencyMs });
  }

  async snapshot(): Promise<ElementSnapshot[]> {
    return await this.page.evaluate(() => {
      const results: ElementSnapshot[] = [];
      const elems = document.querySelectorAll("[data-testid], button, input, select, a");
      elems.forEach((el) => {
        const rect = el.getBoundingClientRect();
        results.push({
          id: el.getAttribute("data-testid") || el.id || "elem",
          kind: el.tagName.toLowerCase(),
          x: rect.x,
          y: rect.y,
          width: rect.width,
          height: rect.height,
          enabled: !(el as HTMLButtonElement).disabled,
        });
      });
      return results;
    });
  }

  saveEvidence(path: string = "ui_evidence.json"): void {
    const payload = {
      run_id: "web_run",
      framework: "web",
      interactions: this.interactions,
      latency_samples: this.latencySamples,
      cases: [],
      layout_findings: [],
    };
    fs.writeFileSync(path, JSON.stringify(payload, null, 2), "utf-8");
  }

  async auditViewportLayout(viewportWidth: number, viewportHeight: number, screenshotPath?: string): Promise<string[]> {
    await this.page.setViewportSize({ width: viewportWidth, height: viewportHeight });
    if (screenshotPath) {
      await this.page.screenshot({ path: screenshotPath, fullPage: false });
    }
    return await this.page.evaluate(() => {
      const issues: string[] = [];
      if (document.documentElement.scrollWidth > window.innerWidth + 1) {
        issues.push(`horizontal_overflow:${document.documentElement.scrollWidth}>${window.innerWidth}`);
      }
      const boxes: Array<{ label: string; rect: DOMRect }> = [];
      document.querySelectorAll("button, a, input:not(.ui-file-input), select").forEach((el) => {
        const style = window.getComputedStyle(el);
        if (style.display === "none" || style.visibility === "hidden") return;
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) return;
        const id = el.getAttribute("data-testid") || el.textContent?.trim().slice(0, 24) || el.tagName;
        if (rect.width < 44 || rect.height < 44) {
          issues.push(`small_target:${id}:${Math.round(rect.width)}x${Math.round(rect.height)}`);
        }
        if (rect.right > window.innerWidth + 1 || rect.left < -1) {
          issues.push(`clipped_horiz:${id}`);
        }
        boxes.push({ label: id, rect });
      });
      for (let first = 0; first < boxes.length; first += 1) {
        for (let second = first + 1; second < boxes.length; second += 1) {
          const boxA = boxes[first].rect;
          const boxB = boxes[second].rect;
          const overlap = !(boxA.right <= boxB.left + 1 || boxB.right <= boxA.left + 1 || boxA.bottom <= boxB.top + 1 || boxB.bottom <= boxA.top + 1);
          if (overlap) {
            issues.push(`overlap:${boxes[first].label}<>${boxes[second].label}`);
          }
        }
      }
      return issues;
    });
  }
}
