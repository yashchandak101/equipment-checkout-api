import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries } from "@/api/queries";
import { sayProblem } from "@/components/ui/messages";
import { type Hook, hang } from "@/lib/storeroom";

type Move = { item: number; to: Hook | null };

/** Moves an item on the screen at once, and puts it back if the API says no. */
export function useMoves() {
  const cache = useQueryClient();
  const { queryKey } = queries.racks();
  return useMutation({
    mutationKey: ["move"],
    mutationFn: async ({ item, to }: Move) => {
      const params = { path: { asset_id: item } };
      if (to) {
        await unwrap(api.PUT("/api/v1/assets/{asset_id}/spot/", { params, body: to }));
      } else {
        await unwrap(api.DELETE("/api/v1/assets/{asset_id}/spot/", { params }));
      }
    },
    onMutate: async ({ item, to }) => {
      await cache.cancelQueries({ queryKey });
      const before = cache.getQueryData(queryKey);
      cache.setQueryData(queryKey, (racks) => racks && hang(racks, item, to));
      return { before };
    },
    onError: (error, _, context) => {
      cache.setQueryData(queryKey, context?.before);
      sayProblem(error);
    },
    onSettled: () => {
      // While more are on their way, an answer from before them would jump back and forth.
      if (cache.isMutating({ mutationKey: ["move"] }) === 1) {
        void cache.invalidateQueries({ queryKey });
      }
    },
  });
}
