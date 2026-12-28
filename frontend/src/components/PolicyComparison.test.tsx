import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import studio from '../test/loadStudio';
import { PolicyComparison } from './PolicyComparison';

describe('PolicyComparison', () => {
  it('switches between precomputed one-setting scenarios and shows the trade', async () => {
    const user = userEvent.setup();
    render(<PolicyComparison data={studio} onOpenCase={vi.fn()} />);

    expect(
      screen.getByRole('group', { name: 'Old verdict for R1 as proposed: BLOCK' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('group', { name: 'New verdict for R1 as proposed: BLOCK' }),
    ).toBeInTheDocument();

    const triggerOff = screen.getByRole('radio', { name: 'Disabled' });
    await user.click(triggerOff);
    expect(triggerOff).toBeChecked();

    expect(
      screen.getByRole('group', {
        name: 'New verdict for Disable the soft trigger: INCONCLUSIVE',
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Disabling the soft trigger restores C014 and loses C021\./),
    ).toBeInTheDocument();
    expect(screen.getByText(/Affected case IDs:\s*C014 and C021/)).toBeInTheDocument();
    expect(screen.getByText('Candidate gains')).toBeInTheDocument();
    expect(screen.getByText('Candidate losses')).toBeInTheDocument();
    expect(screen.getByText(/never combines settings/)).toBeInTheDocument();

    const oneAttempt = screen.getByRole('radio', { name: '1 attempt' });
    await user.click(oneAttempt);

    expect(oneAttempt).toBeChecked();
    expect(triggerOff).not.toBeChecked();
    expect(
      screen.getByRole('group', {
        name: 'New verdict for Limit the candidate to one attempt: INCONCLUSIVE',
      }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Affected case IDs:\s*I017, C014, and C021/)).toBeInTheDocument();
  });
});
