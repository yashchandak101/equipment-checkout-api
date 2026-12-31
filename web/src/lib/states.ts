import type { components } from "@/api/schema";

type State = components["schemas"]["State"];

/** India's states and territories. */
export const STATES: Record<State, string> = {
  JK: "Jammu and Kashmir",
  HP: "Himachal Pradesh",
  PB: "Punjab",
  CH: "Chandigarh",
  UK: "Uttarakhand",
  HR: "Haryana",
  DL: "Delhi",
  RJ: "Rajasthan",
  UP: "Uttar Pradesh",
  BR: "Bihar",
  SK: "Sikkim",
  AR: "Arunachal Pradesh",
  NL: "Nagaland",
  MN: "Manipur",
  MZ: "Mizoram",
  TR: "Tripura",
  ML: "Meghalaya",
  AS: "Assam",
  WB: "West Bengal",
  JH: "Jharkhand",
  OD: "Odisha",
  CG: "Chhattisgarh",
  MP: "Madhya Pradesh",
  GJ: "Gujarat",
  DH: "Dadra and Nagar Haveli and Daman and Diu",
  MH: "Maharashtra",
  KA: "Karnataka",
  GA: "Goa",
  LD: "Lakshadweep",
  KL: "Kerala",
  TN: "Tamil Nadu",
  PY: "Puducherry",
  AN: "Andaman and Nicobar Islands",
  TS: "Telangana",
  AP: "Andhra Pradesh",
  LA: "Ladakh",
};

export const STATE_CHOICES = Object.entries(STATES)
  .map(([code, name]) => ({ code: code as State, name }))
  .sort((a, b) => a.name.localeCompare(b.name));
