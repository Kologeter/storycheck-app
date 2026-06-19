"""Story providers: a single StoryProvider interface over the Instagram scrapers.

The concrete adapters wrap the existing scraper modules (conn_to_story / storynavigationapi /
insta_viewer / instagram_direct) — they are introduced when those modules move under
_internal/ in a later sub-slice. base.py / chain.py / mock_provider.py are added first
(pure, network-free) so services and tests can depend on the interface immediately.
"""
