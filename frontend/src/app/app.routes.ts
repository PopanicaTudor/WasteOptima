import { Routes } from '@angular/router';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
  {
    path: 'dashboard',
    title: 'Dashboard operațional · WasteOptima',
    loadComponent: () => import('./features/dashboard/dashboard').then((module) => module.Dashboard),
  },
  {
    path: 'urban-analysis',
    title: 'Analiză urbană · WasteOptima',
    loadComponent: () =>
      import('./features/urban-analysis/urban-analysis').then((module) => module.UrbanAnalysis),
  },
  {
    path: 'simulations',
    title: 'Simulări și rezultate · WasteOptima',
    loadComponent: () => import('./features/simulations/simulations').then((module) => module.Simulations),
  },
  {
    path: 'history',
    title: 'Istoric · WasteOptima',
    loadComponent: () => import('./features/history/history').then((module) => module.History),
  },
  {
    path: 'administration',
    title: 'Administrare · WasteOptima',
    loadComponent: () =>
      import('./features/administration/administration').then((module) => module.Administration),
  },
  {
    path: '**',
    title: 'Pagină negăsită · WasteOptima',
    loadComponent: () => import('./features/not-found/not-found').then((module) => module.NotFound),
  },
];
