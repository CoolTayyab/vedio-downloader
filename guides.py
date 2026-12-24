"""Guide articles and the copyright page. app.py adds these to its info pages.

GUIDES: slug -> (title, search description, short card text, HTML body)
"""

GUIDES = {
    "back-up-your-own-videos": (
        "How to Back Up Videos You Posted on YouTube, Facebook, Instagram and TikTok",
        "Lost the original of a video you posted? See the official ways to get your own uploads back from YouTube, Facebook, Instagram and TikTok.",
        "Get your own uploads back, starting with each site's official export.",
        """
<p>If you posted a video and lost the original file, start with the site's own download or export option. It is made for account owners, it includes your private videos, and it keeps you within the site's rules. Menus move around, so if a name below has changed, search the site's help pages for "download your data".</p>
<h2>YouTube</h2>
<p>For one video, open YouTube Studio on a computer, go to Content, open the three-dot menu beside the video and choose Download. YouTube may give you a compressed copy instead of the file you uploaded.</p>
<p>For a whole channel, use Google Takeout. Select only YouTube, ask for the export, and wait for the email. A big channel can take hours or longer to prepare.</p>
<h2>Facebook and Instagram</h2>
<p>Both have an option to download your information, found in the account settings. Choose only posts or media, pick a date range and select high media quality. The default quality may be lower, and people often notice that only after the export has finished.</p>
<h2>TikTok</h2>
<p>Open your own video, tap the share or three-dot button and choose Save video. The saved copy normally carries a watermark. If you still have the project in your editing app, exporting it again gives a cleaner result.</p>
<h2>Which way should you choose?</h2>
<table>
<tr><th>Situation</th><th>Best place to start</th></tr>
<tr><td>One video</td><td>The download or save button on the video itself</td></tr>
<tr><td>A whole account</td><td>The site's data export</td></tr>
<tr><td>Private videos</td><td>The data export, because link tools can't open private videos</td></tr>
<tr><td>You need the best quality</td><td>The original on your phone, camera or editing app</td></tr>
</table>
<h2>Keep the next one safe</h2>
<ol>
<li>Save the finished video before you upload it. Every site compresses what it receives.</li>
<li>Keep two copies in different places, such as a computer and a cloud drive.</li>
<li>Use names you can search, such as 2026-12-shop-opening.mp4.</li>
<li>Open the backup once a year and check that it still plays.</li>
</ol>
<h2>What about videos from other people?</h2>
<p>A video you appear in isn't always yours. If a friend, a client or an event company made it, ask them for the file. They will probably have a better copy than any website does.</p>"""),

    "make-video-smaller": (
        "How to Make a Video Smaller for WhatsApp or Email",
        "Video too big to send? Learn which setting shrinks it most, how to work out the right bitrate, and when to share a link instead.",
        "What to change first, and how to work out the right settings.",
        """
<p>Trim the video first, then lower the resolution to 720p or 480p, and only then reduce the bitrate. That order keeps the picture as clear as possible. If the video is still too big, send a link instead of the file.</p>
<h2>What decides the size of a video?</h2>
<p>Two things: how long it is, and how much data is used for each second. The second one is called the bitrate. You can work out the size yourself:</p>
<pre>size in MB = bitrate in Mbps x seconds / 8</pre>
<p>A two-minute video at 8 Mbps is 8 x 120 / 8 = 120 MB. At 2 Mbps the same video is 30 MB.</p>
<h2>Work backwards from the limit</h2>
<p>Suppose you may send 25 MB and the video lasts 100 seconds. The highest total bitrate is 25 x 8 / 100 = 2 Mbps, and that includes the sound. Aim a little lower, around 1.8 Mbps, to leave some room.</p>
<table>
<tr><th>Total bitrate</th><th>Size of 1 minute</th><th>Reasonable for</th></tr>
<tr><td>1 Mbps</td><td>7.5 MB</td><td>480p, talking or slides</td></tr>
<tr><td>2 Mbps</td><td>15 MB</td><td>720p with little movement</td></tr>
<tr><td>4 Mbps</td><td>30 MB</td><td>720p with movement, or a calm 1080p video</td></tr>
<tr><td>8 Mbps</td><td>60 MB</td><td>1080p with a lot of movement</td></tr>
</table>
<p>The sizes come from the formula. The last column is a starting point, so check the result with your own eyes.</p>
<h2>Do it with HandBrake (free)</h2>
<ol>
<li>Open your video in HandBrake on a computer.</li>
<li>Set the range to keep only the part you need.</li>
<li>Choose a 720p or 480p preset.</li>
<li>On the Video tab, keep the constant quality setting, or enter an average bitrate from the sum above.</li>
<li>Export 20 seconds as a test, watch it, then export the rest.</li>
</ol>
<p>On a phone, the built-in editor can trim the video, and many editing apps let you pick the resolution when you export.</p>
<h2>Sending on WhatsApp</h2>
<p>WhatsApp compresses videos that you send as normal media. To keep the quality, attach the file as a document. Its size limits have changed over the years, so check the current one in WhatsApp's help pages.</p>
<h2>When a link is better</h2>
<p>For a long video, upload it to a cloud drive and share the link. The other person gets the full quality and can watch without filling up their phone. Check that the link is open only to the people you want.</p>
<h2>Mistakes to avoid</h2>
<ul>
<li><strong>Putting it in a ZIP.</strong> Video is already compressed, so this saves almost nothing.</li>
<li><strong>Compressing the same file again and again.</strong> Each round loses more detail. Always start from the original.</li>
<li><strong>Deleting the original.</strong> You can't get the quality back from the small copy.</li>
</ul>
<p>Not sure which resolution to use? See the <a href="/video-quality-guide">video quality guide</a>.</p>"""),

    "video-will-not-play": (
        "Video Won't Play or Has No Sound? How to Fix It",
        "Black screen, no sound or an unsupported format message? Find out if the file, the player or the codec is the problem, and fix it.",
        "Find out whether the file, the player or the codec is to blame.",
        """
<p>Open the file in VLC first. If it plays there, the video is fine and your usual player can't read its format. If VLC can't play it either, the file is probably incomplete or damaged, and you should get it again.</p>
<h2>Why does an MP4 fail when other MP4s work?</h2>
<p>MP4 is only a container, like a box. Inside are a picture track and a sound track, and each is packed with a codec. Two files can both end in .mp4 and still hold different codecs.</p>
<table>
<tr><th>Codec</th><th>Used for</th><th>Support</th></tr>
<tr><td>H.264</td><td>Picture</td><td>Plays on almost everything, including old phones and TVs</td></tr>
<tr><td>H.265 (HEVC)</td><td>Picture</td><td>Common on newer devices, often missing on older ones</td></tr>
<tr><td>VP9 and AV1</td><td>Picture</td><td>Good in modern browsers, mixed on TVs and older phones</td></tr>
<tr><td>AAC</td><td>Sound</td><td>Plays on almost everything</td></tr>
<tr><td>Opus</td><td>Sound</td><td>Good in browsers, but some TVs and players stay silent</td></tr>
</table>
<h2>Sound but no picture</h2>
<p>The player understands the sound but not the picture codec. Use VLC, or convert the video to H.264.</p>
<h2>Picture but no sound</h2>
<ol>
<li>Try another video, to rule out the volume, the headphones or a Bluetooth speaker that is still connected.</li>
<li>Open the file in VLC and look at the Audio menu. If there is no audio track, the file has no sound in it.</li>
<li>If VLC plays the sound, convert the audio to AAC for your other player.</li>
</ol>
<h2>It stops halfway or won't open</h2>
<p>The download or copy was probably cut off. Compare the file size with the original if you can, then copy it again. Many MP4 files keep an index at the end, so a file with a missing ending may not open at all.</p>
<h2>It stutters</h2>
<p>The device may be too slow for the video. Close other apps, copy the file from the USB stick to the device, or use a lower resolution.</p>
<h2>How to convert it once and be done</h2>
<ol>
<li>Install HandBrake, which is free, on a computer.</li>
<li>Open the video and choose MP4 as the format.</li>
<li>Choose H.264 for the video and AAC for the audio.</li>
<li>Start the conversion, and keep the original until you have checked the new file.</li>
</ol>
<p>Renaming the file from .mkv to .mp4 is not a conversion. It changes the label on the box and leaves the contents as they were.</p>
<p>If the video plays but the subtitles don't show, read <a href="/how-to-use-srt-subtitles">how to use SRT subtitles</a>.</p>"""),

    "free-to-use-videos": (
        "Where to Find Videos You Can Legally Download and Reuse",
        "Where to find public domain and Creative Commons videos, what each licence allows, and how to give credit the right way.",
        "Good sources, and what each licence lets you do.",
        """
<p>Look for videos that are in the public domain, that carry a Creative Commons licence, or that come from a stock site with a free licence. Read the licence on the page of the video itself, because one website can hold videos with different rules.</p>
<h2>Good places to look</h2>
<ul>
<li><strong>Wikimedia Commons:</strong> each file has a licence box and the name of the author.</li>
<li><strong>Internet Archive:</strong> old films, lectures and home movies. Check the rights note on each item, because not everything there is free to reuse.</li>
<li><strong>NASA:</strong> space and science footage that is generally free to use. Its media guidelines cover logos and people.</li>
<li><strong>Pexels and Pixabay:</strong> short stock clips under each site's own free licence.</li>
<li><strong>Blender's open films:</strong> animated films such as Big Buck Bunny, released under Creative Commons.</li>
</ul>
<h2>What the licences mean</h2>
<table>
<tr><th>Licence</th><th>What it lets you do</th></tr>
<tr><td>Public domain or CC0</td><td>Use it for any purpose. Credit is polite but not required</td></tr>
<tr><td>CC BY</td><td>Use and change it, even in paid work, if you give credit</td></tr>
<tr><td>CC BY-SA</td><td>The same, but your changed version must carry the same licence</td></tr>
<tr><td>CC BY-NC</td><td>Use it with credit, but not for commercial purposes</td></tr>
<tr><td>CC BY-ND</td><td>Share it with credit, but don't share changed versions</td></tr>
</table>
<p>This is a summary. The full terms are on creativecommons.org.</p>
<h2>How to give credit</h2>
<p>Include the title, the author, the source and the licence. For example:</p>
<pre>"Big Buck Bunny" by Blender Foundation, peach.blender.org, CC BY 3.0</pre>
<p>Put it in the video description or the end credits, and mention it if you changed anything.</p>
<h2>Easy mistakes</h2>
<ul>
<li><strong>Believing "no copyright" in a title.</strong> Anyone can type that. Look for a real licence from the person who made the video.</li>
<li><strong>Thinking credit is always enough.</strong> Credit doesn't replace permission when the video has no open licence.</li>
<li><strong>Forgetting the music.</strong> The song in a video can have a different owner from the pictures.</li>
<li><strong>Not saving proof.</strong> Keep a screenshot of the licence page with the date, in case the page changes.</li>
</ul>
<h2>When you can't find a licence</h2>
<p>Ask the owner. A short message works: say which video you want, where you will use it and for how long. Keep the reply. If nobody answers, choose another video.</p>"""),

    "mp4-mkv-webm-mp3-explained": (
        "MP4, MKV, WebM, MP3 or M4A: Which Format Should You Use?",
        "MP4 plays almost anywhere, MKV holds more, and MP3 is sound only. Compare common video and audio formats and pick the right one.",
        "A plain comparison of common video and audio formats.",
        """
<p>Use MP4 for video and MP3 for sound if you want files that open nearly everywhere. The other formats make sense in particular cases, such as several subtitle tracks or a video for your own website.</p>
<h2>The formats side by side</h2>
<table>
<tr><th>Format</th><th>Holds</th><th>Choose it when</th></tr>
<tr><td>MP4</td><td>Video, sound, basic subtitles</td><td>The file has to work on phones, TVs and editing apps</td></tr>
<tr><td>MKV</td><td>Video with many sound and subtitle tracks</td><td>You keep several languages in one file and use a player such as VLC</td></tr>
<tr><td>WebM</td><td>Video and sound for the web</td><td>You are putting a video on a web page</td></tr>
<tr><td>MOV</td><td>Video and sound</td><td>You edit on Apple devices</td></tr>
<tr><td>MP3</td><td>Sound only</td><td>It must play on any device, including old car stereos</td></tr>
<tr><td>M4A</td><td>Sound only, usually AAC</td><td>You want good sound in a small file on a newer device</td></tr>
</table>
<h2>Does the format decide the quality?</h2>
<p>Not by itself. The quality comes from the original recording, the codec and the bitrate. An MP4 can look excellent or terrible, and so can an MKV.</p>
<h2>What happens when you convert?</h2>
<p>There are two very different kinds of conversion:</p>
<ul>
<li><strong>Changing only the container.</strong> The picture and sound are copied as they are into a new file. It is quick and nothing is lost, but the codecs have to suit the new container.</li>
<li><strong>Encoding again.</strong> The picture or sound is compressed from scratch. It takes longer and loses a little quality each time.</li>
</ul>
<p>Turning a small MP3 into a "high quality" one doesn't bring back lost sound. The file gets bigger and sounds the same.</p>
<h2>Quick answers for common jobs</h2>
<ul>
<li><strong>Sending a video to family:</strong> MP4 at 720p.</li>
<li><strong>Listening to your own recorded lecture:</strong> MP3.</li>
<li><strong>Playing from a USB stick on a TV:</strong> MP4 with H.264 video and AAC sound.</li>
<li><strong>Storing a film with three languages:</strong> MKV.</li>
</ul>
<h2>What this site gives you</h2>
<p>You can choose MP4 for video, MP3 for sound, or a separate SRT file for subtitles. If a file doesn't open on your device, see <a href="/video-will-not-play">how to fix a video that won't play</a>.</p>"""),
}

COPYRIGHT_PAGE = (
    "Copyright and Takedown Requests",
    "How copyright owners can contact Tayyab's Downloader about a link, and what to include in the message.",
    """
<p>This tool is for videos you own, videos in the public domain, and videos you have permission to save. It has no video library and no public list of files. Each file is prepared for the person who asked for it, then deleted within about an hour.</p>
<h2>If you own the copyright</h2>
<p>If you want us to look at a link to your work, email <strong>{email}</strong> with:</p>
<ol>
<li>Your name, and who you represent if the work isn't your own.</li>
<li>The title of the work and the exact link to it.</li>
<li>A short statement that you own the rights or act for the owner.</li>
<li>An email address where we can reply.</li>
</ol>
<p>We may block a link or a user after reviewing a request. We can't remove a video from YouTube, Facebook or any other site. For that, use the copyright form on the site where it was posted.</p>
<h2>If you use this tool</h2>
<p>Follow the rules of the site a video comes from and the law in your country. The <a href="/terms">terms of use</a> apply to every download. If you need videos you can reuse, start with <a href="/free-to-use-videos">where to find free-to-use videos</a>.</p>""")
