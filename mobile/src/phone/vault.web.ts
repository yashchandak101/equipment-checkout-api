/** Browsers don't have anything better. The web version is for trying the app and testing it. */
export const vault = {
  read: async (name: string) => localStorage.getItem(name),
  write: async (name: string, value: string) => localStorage.setItem(name, value),
  erase: async (name: string) => localStorage.removeItem(name),
};
