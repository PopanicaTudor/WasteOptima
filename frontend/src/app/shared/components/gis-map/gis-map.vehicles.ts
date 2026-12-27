import { FractionFilter, RunVehicle } from '../../../core/simulation/simulation.models';
import { fillBasisPoints } from './gis-map.operations';

export function matchingVehicles(vehicles: RunVehicle[], fraction: FractionFilter): RunVehicle[] {
  return fraction === 'all' ? vehicles : vehicles.filter((vehicle) => vehicle.fraction_code === fraction);
}

export function vehicleLoadBasisPoints(vehicle: RunVehicle): number | null {
  return fillBasisPoints(BigInt(vehicle.load_ml), BigInt(vehicle.capacity_ml));
}
