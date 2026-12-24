"""2.5D picture motion: depth parallax clips that replace the still-image camera move.

See docs/VIDEO_STYLE.md. ``video_style`` decides whether an episode uses it; ``renderer.MotionRenderer`` gives the
Long and Short renderers a checked, picture-only clip per shot, or None to keep today's still-image filter.
"""
