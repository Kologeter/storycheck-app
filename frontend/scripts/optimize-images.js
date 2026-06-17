const sharp = require('sharp');
const fs = require('fs').promises;
const path = require('path');

const IMAGES_DIR = path.join(__dirname, '../public/images');
const OUTPUT_DIR = path.join(__dirname, '../public/images/webp');

async function convertToWebP() {
  try {
    // Create output directory if it doesn't exist
    await fs.mkdir(OUTPUT_DIR, { recursive: true });

    // Get all image files
    const files = await fs.readdir(IMAGES_DIR);
    const imageFiles = files.filter(file => 
      /\.(png|jpg|jpeg)$/i.test(file)
    );

    console.log('Converting images to WebP...');

    for (const file of imageFiles) {
      const inputPath = path.join(IMAGES_DIR, file);
      const outputPath = path.join(OUTPUT_DIR, `${path.parse(file).name}.webp`);

      // Convert to WebP with quality 80
      await sharp(inputPath)
        .webp({ quality: 80 })
        .toFile(outputPath);

      console.log(`Converted ${file} to WebP`);
    }

    // Special handling for og-image
    const ogImagePath = path.join(IMAGES_DIR, 'og-image.png');
    if (await fs.access(ogImagePath).then(() => true).catch(() => false)) {
      await sharp(ogImagePath)
        .resize(1200, 630, {
          fit: 'cover',
          position: 'center'
        })
        .webp({ quality: 80 })
        .toFile(path.join(OUTPUT_DIR, 'og-image.webp'));
      console.log('Created optimized og-image.webp');
    }

    // Special handling for logo
    const logoPath = path.join(IMAGES_DIR, 'logo.png');
    if (await fs.access(logoPath).then(() => true).catch(() => false)) {
      await sharp(logoPath)
        .resize(512, 512, {
          fit: 'contain',
          background: { r: 0, g: 0, b: 0, alpha: 0 }
        })
        .webp({ quality: 90 })
        .toFile(path.join(OUTPUT_DIR, 'logo.webp'));
      console.log('Created optimized logo.webp');
    }

    console.log('All images converted successfully!');
  } catch (error) {
    console.error('Error converting images:', error);
    process.exit(1);
  }
}

convertToWebP(); 