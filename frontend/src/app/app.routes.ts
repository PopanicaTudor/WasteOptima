import { Routes } from '@angular/router';
import { loginOnly, requireRole } from './core/firebase/auth.guards';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
  {
    path: 'login',
    title: 'Autentificare · WasteOptima',
    canActivate: [loginOnly],
    loadComponent: () => import('./features/login/login').then((module) => module.Login),
  },
  {
    path: 'dashboard',
    canActivate: [requireRole],
    title: 'Dashboard operațional · WasteOptima',
    loadComponent: () => import('./features/dashboard/dashboard').then((module) => module.Dashboard),
  },
  {
    path: 'urban-analysis',
    canActivate: [requireRole],
    title: 'Analiză urbană · WasteOptima',
    loadComponent: () =>
      import('./features/urban-analysis/urban-analysis').then((module) => module.UrbanAnalysis),
  },
  {
    path: 'simulations',
    canActivate: [requireRole],
    title: 'Simulări și rezultate · WasteOptima',
    loadComponent: () => import('./features/simulations/simulations').then((module) => module.Simulations),
  },
  {
    path: 'history',
    canActivate: [requireRole],
    title: 'Istoric · WasteOptima',
    loadComponent: () => import('./features/history/history').then((module) => module.History),
  },
  {
    path: 'administration',
    canActivate: [requireRole],
    title: 'Administrare · WasteOptima',
    loadComponent: () =>
      import('./features/administration/administration').then((module) => module.Administration),
  },
  {
    path: '**',
    canActivate: [requireRole],
    title: 'Pagină negăsită · WasteOptima',
    loadComponent: () => import('./features/not-found/not-found').then((module) => module.NotFound),
  },
];
