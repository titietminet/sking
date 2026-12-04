export const disciplines = { alpin: "Ski alpin", randonnee: "Ski de randonnée", snowboard: "Snowboard" } as const;
export type Discipline = keyof typeof disciplines;

export const equipmentKinds = { ski: "Skis", snowboard: "Planches", binding: "Fixations", boot: "Chaussures" } as const;
export type EquipmentKind = keyof typeof equipmentKinds;
