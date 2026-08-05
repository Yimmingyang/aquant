# Intro Consent Modal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use $superpower-subagents (recommended) or $superpower-executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking via update_plan.

**Goal:** Add a first-visit Chinese usage-instructions modal that blocks the quant system until the user clicks “我已阅读并同意”, then remembers acceptance in the current browser only.

**Architecture:** Keep the feature fully frontend-only inside the existing React shell. Store acceptance in `localStorage`, render a blocking modal at the `Shell` level, and style it in the shared stylesheet so it covers both desktop and mobile.

**Tech Stack:** React, TypeScript, localStorage, existing Vite frontend, CSS

---

### Task 1: Add a failing regression test for the intro consent copy and storage key

**Files:**
- Modify: `tests/test_fast_react_terminal_copy.py`
- Test: `tests/test_fast_react_terminal_copy.py`

- [ ] **Step 1: Write the failing test**

```python
def test_fast_terminal_intro_modal_copy_and_storage_key():
    app_source = Path("web/src/App.tsx").read_text(encoding="utf-8")

    assert "使用说明" in app_source
    assert "我已阅读并同意" in app_source
    assert "aquant_intro_accepted" in app_source
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_fast_react_terminal_copy.py -q -p no:cacheprovider`
Expected: FAIL because the modal copy and storage key are not present yet.

- [ ] **Step 3: Keep existing branding assertions**

```python
assert "\u0041\u80a1" in app_source
assert 'reasons.join("?")' not in app_source
```

- [ ] **Step 4: Run test to verify it still fails for the new reason**

Run: `python -m pytest tests/test_fast_react_terminal_copy.py -q -p no:cacheprovider`
Expected: FAIL only on the new intro-modal assertions.

- [ ] **Step 5: Commit**

```bash
git add tests/test_fast_react_terminal_copy.py
git commit -m "test: cover intro consent modal copy"
```

### Task 2: Add the intro consent modal component and Shell-level state

**Files:**
- Modify: `web/src/App.tsx`
- Test: `tests/test_fast_react_terminal_copy.py`

- [ ] **Step 1: Add local storage key and accepted state**

```tsx
const INTRO_CONSENT_KEY = "aquant_intro_accepted";

const [introAccepted, setIntroAccepted] = useState(() => {
  try {
    return localStorage.getItem(INTRO_CONSENT_KEY) === "true";
  } catch {
    return false;
  }
});
```

- [ ] **Step 2: Add the modal component with usage-instructions copy**

```tsx
function IntroConsentModal({ onAccept }: { onAccept: () => void }) {
  return (
    <div className="intro-modal-backdrop">
      <section className="intro-modal" role="dialog" aria-modal="true" aria-labelledby="intro-modal-title">
        <span className="eyebrow">首次使用</span>
        <h2 id="intro-modal-title">使用说明</h2>
        <div className="intro-modal-body">
          <h3>1. 系统定位</h3>
          <p>本系统是 A 股量化辅助分析系统，用于行情查看、选股、策略研究、回测复盘、持仓分析和风险提示。</p>
          <h3>2. 数据与结果说明</h3>
          <p>行情、K 线、策略扫描、回测和风控结果依赖当前数据源与用户输入，仅供研究参考。</p>
          <h3>3. 使用边界</h3>
          <p>系统不自动下单，不代客交易，不构成任何投资建议，也不保证收益。</p>
          <h3>4. 风险提示</h3>
          <p>用户应自行判断市场风险、流动性风险、回撤风险和个股波动风险，并独立承担投资决策后果。</p>
          <h3>5. 持仓与账号说明</h3>
          <p>登录后可使用持仓管理、自选股、交易日记和后台账号能力；持仓分析结果依赖你录入的成本、股数和止盈止损设置。</p>
          <h3>6. 同意后继续</h3>
          <p>点击下方按钮表示你已阅读并理解以上使用说明。</p>
        </div>
        <button className="primary-button" onClick={onAccept}>我已阅读并同意</button>
      </section>
    </div>
  );
}
```

- [ ] **Step 3: Wire acceptance into Shell**

```tsx
function acceptIntro() {
  try {
    localStorage.setItem(INTRO_CONSENT_KEY, "true");
  } catch {
    auth.setMessage("使用说明确认保存失败，请刷新后重试");
    return;
  }
  setIntroAccepted(true);
}
```

- [ ] **Step 4: Render the modal at Shell level**

```tsx
{!introAccepted ? <IntroConsentModal onAccept={acceptIntro} /> : null}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_fast_react_terminal_copy.py -q -p no:cacheprovider`
Expected: PASS

### Task 3: Add modal styles for desktop and mobile

**Files:**
- Modify: `web/src/styles.css`
- Test: `tests/test_fast_react_terminal_copy.py`

- [ ] **Step 1: Add blocking backdrop and card styles**

```css
.intro-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1200;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(4, 10, 24, 0.78);
  backdrop-filter: blur(8px);
}

.intro-modal {
  width: min(760px, 100%);
  max-height: min(88vh, 920px);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 24px;
  border: 1px solid rgba(120, 170, 255, 0.22);
  border-radius: 20px;
  background: #0b1220;
  box-shadow: 0 24px 80px rgba(0, 0, 0, 0.42);
}
```

- [ ] **Step 2: Add body scrolling and readable copy**

```css
.intro-modal-body {
  overflow: auto;
  display: grid;
  gap: 12px;
  padding-right: 6px;
  color: #d7e3ff;
  line-height: 1.72;
}

.intro-modal-body h3 {
  margin: 0;
  font-size: 15px;
  color: #ffffff;
}

.intro-modal-body p {
  margin: 0;
}
```

- [ ] **Step 3: Add mobile adjustments**

```css
@media (max-width: 760px) {
  .intro-modal-backdrop {
    padding: 12px;
  }

  .intro-modal {
    max-height: 92vh;
    padding: 18px;
    border-radius: 16px;
  }
}
```

- [ ] **Step 4: Run frontend build**

Run: `npm --prefix web run build`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add web/src/App.tsx web/src/styles.css tests/test_fast_react_terminal_copy.py
git commit -m "feat: add first-visit usage instructions modal"
```

### Task 4: Verify no regressions in existing copy checks

**Files:**
- Modify: none
- Test: `tests/test_fast_react_terminal_copy.py`

- [ ] **Step 1: Run the focused regression test**

Run: `python -m pytest tests/test_fast_react_terminal_copy.py -q -p no:cacheprovider`
Expected: PASS

- [ ] **Step 2: Run the full backend/frontend-safe test suite used in this workspace**

Run: `python -m pytest tests -q -p no:cacheprovider`
Expected: PASS

- [ ] **Step 3: Note deployment follow-up**

```text
If build and tests pass, deploy the updated frontend bundle so the usage-instructions modal appears in production on first visit.
```

## Verification

- The first visit shows a blocking modal titled `使用说明`
- The modal includes `我已阅读并同意`
- Clicking the button writes `aquant_intro_accepted=true` to `localStorage`
- Reloading the same browser no longer shows the modal
- Existing A股 branding checks remain green

## Next skill:

`$superpower-executing-plans`
