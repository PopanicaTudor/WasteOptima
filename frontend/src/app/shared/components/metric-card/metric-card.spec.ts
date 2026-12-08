import { TestBed } from '@angular/core/testing';
import { MetricCard } from './metric-card';

describe('MetricCard', () => {
  it('renders the metric label and announces that data is unavailable', async () => {
    const fixture = TestBed.createComponent(MetricCard);
    fixture.componentRef.setInput('label', 'Containere');
    fixture.componentRef.setInput('icon', 'container');
    await fixture.whenStable();

    const card: HTMLElement = fixture.nativeElement;
    expect(card.querySelector('h3')?.textContent).toBe('Containere');
    expect(card.querySelector('p span[aria-hidden="true"]')?.textContent).toBe('—');
    expect(card.querySelector('.visually-hidden')?.textContent).toBe('Date indisponibile');
  });
});
