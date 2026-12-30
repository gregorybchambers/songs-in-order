# Security

songs-in-order runs only on your computer. It talks to Spotify (and, if you use the optional
date adapter, TIDAL) with your own logins, which are stored in your working folder
(`songs-in-order-run/`) with owner-only permissions. With `plan --musicbrainz`, artist names and links
from your export, and the contact address you gave, go to MusicBrainz. Nothing is sent anywhere else.

To report a security problem, open a GitHub security advisory on this repository
("Security" tab > "Report a vulnerability") rather than a public issue. There is no
bounty and no guaranteed response time.

Never paste tokens, your `.env` or your export into an issue.
