from rest_framework.pagination import CursorPagination


class CursorPages(CursorPagination):
    """Pages by "everything after this row" instead of by page number.

    Page numbers make PostgreSQL count and skip rows, so they get slower as a
    table grows. A cursor goes straight to the right place in an index.
    Set `cursor_ordering` on the view to match one.
    """

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_ordering(self, request, queryset, view):  # type: ignore[no-untyped-def]
        return view.cursor_ordering
