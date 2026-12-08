import { TestBed } from '@angular/core/testing';
import { EmptyState } from './empty-state';

describe('EmptyState', () => {
  it('shows the provided title and explanation', async () => {
    const fixture = TestBed.createComponent(EmptyState);
    fixture.componentRef.setInput('icon', 'history');
    fixture.componentRef.setInput('title', 'Momentan nu există înregistrări');
    fixture.componentRef.setInput('description', 'Operațiunile vor fi afișate aici.');
    await fixture.whenStable();

    const state: HTMLElement = fixture.nativeElement;
    expect(state.querySelector('.title')?.textContent).toBe('Momentan nu există înregistrări');
    expect(state.querySelector('.description')?.textContent).toBe('Operațiunile vor fi afișate aici.');
  });
});
