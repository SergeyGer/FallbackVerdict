import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import studio from './test/loadStudio';

const fetchMock = vi.fn();

beforeEach(() => {
  window.history.replaceState(null, '', '/');
  fetchMock.mockReset();
  fetchMock.mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => studio,
  } as unknown as Response);
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, '', '/');
});

describe('FallbackVerdict studio', () => {
  it('loads studio.json from the Vite base and makes the BLOCK decision obvious', async () => {
    render(<App />);

    expect(
      await screen.findByRole('heading', { level: 1, name: /BLOCK/ }),
    ).toBeInTheDocument();

    expect(fetchMock.mock.calls[0][0]).toBe(`${import.meta.env.BASE_URL}data/studio.json`);
    expect(fetchMock.mock.calls[0][1]).toEqual(
      expect.objectContaining({ signal: expect.anything() }),
    );

    expect(
      await screen.findByRole('heading', { level: 3, name: /^C014 —/ }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Both policies land 2 of 4 useful answers/)).toBeInTheDocument();
    expect(screen.getByText(/cost rose from 1,200 to 2,000 microdollars/)).toBeInTheDocument();
    expect(screen.getAllByText('CRITICAL_WRONG/C014').length).toBeGreaterThan(0);
    expect(screen.getAllByText('COST_INCREASE_OVER_10_PERCENT').length).toBeGreaterThan(0);
  });

  it('opens a case from a #/case/... direct link on a static host', async () => {
    window.location.hash = '#/case/C021';
    render(<App />);

    expect(
      await screen.findByRole('heading', { level: 3, name: /^C021 —/ }),
    ).toBeInTheDocument();
    expect(window.location.hash).toBe('#/case/C021');

    // The compact export card follows the current case and resolves under base.
    expect(screen.getByText('Current selection · C021')).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: /Download C021 compact case/ }),
    ).toHaveAttribute(
      'href',
      `${import.meta.env.BASE_URL}data/exports/v1.0.0/C021-case-v1.0.0.json`,
    );
  });

  it('keeps C021 visible as a gain in the ledger and opens it from there', async () => {
    const user = userEvent.setup();
    render(<App />);

    const ledger = await screen.findByRole('group', { name: 'Change ledger' });
    expect(within(ledger).getByText(/Gains/)).toBeInTheDocument();

    const gainLink = within(ledger).getByRole('link', { name: 'C021' });
    expect(gainLink).toHaveAttribute('href', '#/case/C021');

    await user.click(gainLink);

    expect(
      await screen.findByRole('heading', { level: 3, name: /^C021 —/ }),
    ).toBeInTheDocument();
    expect(window.location.hash).toBe('#/case/C021');
  });

  it('shows DUE_MISMATCH for lane P, the second call, and the reconciled 9900 for I017', async () => {
    window.location.hash = '#/case/I017';
    render(<App />);

    await screen.findByRole('heading', { level: 3, name: /^I017 —/ });

    const panel = document.getElementById('trace-panel-R1');
    expect(panel).not.toBeNull();
    if (!panel) return;

    expect(within(panel).getAllByText('DUE_MISMATCH').length).toBeGreaterThan(0);
    expect(within(panel).getByText('Second call')).toBeInTheDocument();
    expect(within(panel).getByText('9900')).toBeInTheDocument();
    expect(within(panel).getByText('Reconciled answer')).toBeInTheDocument();
  });
});
