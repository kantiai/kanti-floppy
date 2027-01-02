# Three Monsters on One Floppy (`kanti-floppy`)

Three complete books, one offline English narrator, one standard 1.44 MB floppy disk image.

- **Dracula** by Bram Stoker (27 chapters and closing note through THE END)
- **Frankenstein** by Mary Shelley (4 letters, 24 chapters, and Walton's closing continuation)
- **Dr Jekyll and Mr Hyde** by Robert Louis Stevenson (all 10 sections)
- **Narrator:** [Kanti Tiny 1.0.1](https://github.com/kantiai/kanti-tts/releases/tag/v1.0.1) (254 KB, 24 kHz mono English, plain C99 compiled to WebAssembly, Apache-2.0)

Open `MONSTER.HTM` in a modern browser directly from the disk file, disconnect from the internet, tap any title on the disk label, and listen. It runs in a modern browser (WebAssembly, DecompressionStream, Web Audio), not on vintage PC hardware.

Play in your browser or download `MONSTER.IMG`: **https://kantiai.com/floppy/**

## Disk Geometry & Measured Sizes

`MONSTER.IMG` is a deterministic, boot-code-free 2,880-sector FAT12 image (1,474,560 bytes; 512 bytes/sector, 1 reserved sector, two 9-sector FATs, 224 root directory entries, 2,847 data sectors = 1,457,664 usable bytes).

Inside `MONSTER.IMG` sits a single 8.3 file:

- `MONSTER.HTM`: **1,162,955 bytes** (2,272 / 2,847 clusters used; **575 clusters, 294,400 bytes free**; with the 309 unused bytes in the last cluster of the file that makes the 294,709 the page shows)

## Verify an Image Yourself

```sh
python3 verify_fat12.py MONSTER.IMG --compare MONSTER.HTM
```

To extract `MONSTER.HTM` directly from `MONSTER.IMG` without mounting:

```sh
python3 verify_fat12.py MONSTER.IMG --extract ./extracted-MONSTER.HTM
```

## Rebuild `MONSTER.IMG` From Scratch

Requires Python 3.10+ (standard library only).

1. Download the three public-domain source texts (SHA-256 verified by `pack.py`) and the `kanti-tts` 1.0.1 package, kept on the release page of this repository (SHA-512 verified by `pack.py`):
   ```sh
   mkdir -p sources
   curl -fsSL https://www.gutenberg.org/files/345/345-0.txt -o sources/345-0.txt
   curl -fsSL https://www.gutenberg.org/files/84/84-0.txt -o sources/84-0.txt
   curl -fsSL https://www.gutenberg.org/files/43/43-0.txt -o sources/43-0.txt
   curl -fsSL https://github.com/kantiai/kanti-floppy/releases/download/v1.0.0/kanti-tts-1.0.1.tgz -o sources/kanti-tts-1.0.1.tgz
   ```
2. Pack `MONSTER.HTM` and `MONSTER.IMG`:
   ```sh
   python3 pack.py \
     --manifest sources.json \
     --sources-dir sources \
     --voice-tarball sources/kanti-tts-1.0.1.tgz \
     --art assets/floppy-768.webp \
     --out dist
   ```
3. Run the build twice and compare `sha256sum`: fixed timestamps, fixed volume ID (`0x20270101`), and fixed file order produce identical hashes.

## Make Disk Two (Publish Your Own Talking Floppy)

What would you put on Disk Two?

Book clubs, library volunteers, and hardware makers can pack any 1 to 3 rights-cleared public-domain English UTF-8 texts into their own standalone HTML reader and 1.44 MB FAT12 image.

1. Place your rights-cleared UTF-8 `.txt` file(s) in a folder (with provider wrappers removed).
2. Create a manifest JSON like `examples/disk-two-example.json`:
   ```json
   {
     "edition": "disk-two-example",
     "title": "Disk Two: Ghost Stories",
     "books": [
       {
         "id": "story-one",
         "title": "Your Public Domain Title",
         "author": "Author Name",
         "year": 1899,
         "source_file": "story.txt",
         "rights": "Public domain text first published 1899. Provider wrappers removed."
       }
     ]
   }
   ```
3. Run `pack.py`:
   ```sh
   python3 pack.py \
     --manifest examples/disk-two-example.json \
     --sources-dir examples \
     --voice-tarball sources/kanti-tts-1.0.1.tgz \
     --art assets/floppy-768.webp \
     --filename DISKTWO.HTM \
     --image-name DISKTWO.IMG \
     --volume-label DISKTWO \
     --no-middleware \
     --out dist-disk-two
   ```
4. Verify your image:
   ```sh
   python3 verify_fat12.py dist-disk-two/DISKTWO.IMG --filename DISKTWO.HTM --compare dist-disk-two/DISKTWO.HTM
   ```

Swap one title for a local ghost story you have rights to, name the next club, and share the link to your public edition and build instructions.

## Host Round

"Lights down. You have ten seconds each. Which line would you refuse to read in an empty house?"

Play one short extract from each book, take a show of hands, then pass the winning passage to the next group:
- Dracula: https://kantiai.com/floppy/#dracula/1/211
- Frankenstein: https://kantiai.com/floppy/#frankenstein/8/21
- Dr Jekyll and Mr Hyde: https://kantiai.com/floppy/#jekyll/9/38

## Licences & Notices

- **Kanti Tiny 1.0.1** voice engine and weights: Apache-2.0 (`LICENSE`, `NOTICE`, `CMUDICT-LICENSE`). Modified for single-file offline browser playback and lookahead synthesis.
- **Packer, FAT12 tools, and reader UI:** Apache-2.0.
- **Book texts:** Public-domain novels by Bram Stoker (1897), Mary Shelley (1818/1831), and Robert Louis Stevenson (1886), with distribution wrappers and trailing publisher advertisements removed.
- **Put Kanti Tiny in a product:** https://kantiai.com/for-products/
