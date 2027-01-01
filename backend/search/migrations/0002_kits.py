from django.db import migrations

NOTE_KITS = """
CREATE FUNCTION note_kit_for_search() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    it record;
BEGIN
    IF TG_OP = 'DELETE' THEN it := OLD; ELSE it := NEW; END IF;
    INSERT INTO search_change (company_id, kind, object_id)
        VALUES (it.company_id, 'product', it.kit_id);
    RETURN NULL;
END $$;
CREATE TRIGGER note_for_search AFTER INSERT OR DELETE ON rentals_kitcontent
    FOR EACH ROW EXECUTE FUNCTION note_kit_for_search();

CREATE FUNCTION note_kits_with_it_for_search() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO search_change (company_id, kind, object_id)
        SELECT company_id, 'product', kit_id FROM rentals_kitcontent
            WHERE company_id = NEW.company_id AND product_id = NEW.id;
    RETURN NULL;
END $$;
CREATE TRIGGER note_kits_for_search AFTER UPDATE ON rentals_product
    FOR EACH ROW WHEN (OLD.name IS DISTINCT FROM NEW.name)
    EXECUTE FUNCTION note_kits_with_it_for_search();
"""
DROP_NOTE_KITS = """
DROP TRIGGER note_kits_for_search ON rentals_product;
DROP FUNCTION note_kits_with_it_for_search();
DROP TRIGGER note_for_search ON rentals_kitcontent;
DROP FUNCTION note_kit_for_search();
"""


class Migration(migrations.Migration):
    """Searching for a camera also finds the kits with it, so their documents have its name."""

    dependencies = [
        ("search", "0001_initial"),
        ("rentals", "0005_kits_and_gst"),
    ]

    operations = [migrations.RunSQL(NOTE_KITS, DROP_NOTE_KITS)]
