import unittest
from unittest.mock import Mock, patch

from foliocase.channel import episode_queue
from foliocase.pipeline import m1_write_buffer as m1


class OriginalExampleNameTests(unittest.TestCase):
    def test_extracts_meera_from_existing_example_episodes(self):
        office_episode = {
            "episode_id": "ep_book_009_p1",
            "script": {
                "opening_mode": "idea",
                "youtube_description_en": "Meera is asked to commit to Friday.",
                "characters": [{"appearance": "Meera, an Indian team lead in her early thirties."}],
            },
        }
        nurse_episode = {
            "episode_id": "ep_book_010_p1",
            "script": {
                "opening_mode": "idea",
                "youtube_description_en": (
                    "In a fictional example, Nurse Meera is willing to take one patient's life."
                ),
                "characters": [{"appearance": "Fictional Indian nurse in her early thirties."}],
            },
        }

        self.assertIn("Meera", m1.original_example_names(office_episode))
        self.assertIn("Meera", m1.original_example_names(nurse_episode))

    def test_book_fiction_cast_is_not_added_to_example_name_exclusions(self):
        episode = {
            "script": {
                "opening_mode": "fiction",
                "youtube_description_en": "Raskolnikov enters the room.",
                "characters": [{"appearance": "Raskolnikov, a Russian former student."}],
            },
        }

        self.assertEqual(m1.original_example_names(episode), [])

    def test_recent_names_include_buffer_and_recent_uploads_but_not_current_episode(self):
        older = {
            "episode_id": "ep_old_p1",
            "script": {"opening_mode": "idea", "youtube_description_en": "Ravi is asked to decide."},
        }
        current = {
            "episode_id": "ep_current_p1",
            "script": {"opening_mode": "idea", "youtube_description_en": "Asha is asked to decide."},
        }
        buffered = {
            "episode_id": "ep_buffered_p1",
            "script": {"opening_mode": "idea", "youtube_description_en": "Meera is asked to decide."},
        }

        names = m1.recent_original_example_names(
            {"uploaded": [{"episode_id": older["episode_id"]}]},
            [older],
            [current, buffered],
            current_episode_id=current["episode_id"],
        )

        self.assertEqual(names, ["Meera", "Ravi"])

    def test_buffer_reader_limits_lookup_to_recent_episode_folders(self):
        service = Mock()
        service.files.return_value.list.return_value.execute.return_value = {
            "files": [
                {"id": "episode-folder", "name": "ep_book_011_p1"},
                {"id": "other-folder", "name": "not-an-episode"},
            ],
        }
        episode = {"episode_id": "ep_book_011_p1", "script": {"opening_mode": "idea"}}

        with patch.object(episode_queue, "read_json", return_value=episode) as read:
            records = m1.recent_buffer_records(service, "buffer-id", limit=4)

        self.assertEqual(records, [episode])
        read.assert_called_once_with(service, "episode.json", "episode-folder")
        query = service.files.return_value.list.call_args.kwargs
        self.assertEqual(query["orderBy"], "modifiedTime desc")
        self.assertEqual(query["pageSize"], 4)

    def test_guidance_discourages_reuse_without_overriding_book_continuity(self):
        guidance = m1.original_example_guidance(["Meera"])

        self.assertIn("Do not reuse a listed name", guidance)
        self.assertIn("A named person is optional", guidance)
        self.assertIn("established characters from the current book", guidance)
        self.assertIn("locked cast of this book's earlier parts", guidance)

    def test_reused_example_name_is_rejected_but_a_new_name_is_allowed(self):
        with self.assertRaisesRegex(ValueError, "repeated recent name"):
            m1.validate_example_character_names(["Meera", "मीरा"], ["Meera"])

        m1.validate_example_character_names(["Asha", "आशा"], ["Meera"])

    def test_example_name_metadata_must_be_a_list_of_names(self):
        with self.assertRaisesRegex(ValueError, "list of non-empty strings"):
            m1.validate_example_character_names(None, [])

    def test_original_example_does_not_require_a_named_character(self):
        guidance = m1.evidence_guidance({"title": "A Book", "category": "Psychology"})

        self.assertIn("concrete decision", guidance)
        self.assertIn("A named character is optional", guidance)
        self.assertNotIn("named decision", guidance)


if __name__ == "__main__":
    unittest.main()
