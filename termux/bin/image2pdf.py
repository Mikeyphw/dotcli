#!/data/data/com.termux/files/usr/bin/env python3
import os
import sys
import subprocess
from pathlib import Path
from shutil import copy2, move

from rich.console import Console
from rich.progress import track
from rich.panel import Panel

console = Console()

# Supported image extensions
IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.tiff', '.bmp', '.gif', '.jfif'}

def is_image_file(filename):
    return filename.suffix.lower() in IMAGE_EXTENSIONS

def run_command(cmd):
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as e:
        console.print(f"[red]Command failed:[/] {' '.join(cmd)}")
        raise e

def chunk_list(lst, chunk_size):
    for i in range(0, len(lst), chunk_size):
        yield lst[i:i + chunk_size]

def create_pdf_from_images(images, output_pdf):
    cmd = ['convert'] + [str(img) for img in images] + [str(output_pdf)]
    console.print(f"[cyan]Creating PDF:[/] {output_pdf} from {len(images)} images")
    run_command(cmd)

def compress_pdf(pdf_path):
    console.print(f"[cyan]Compressing PDF:[/] {pdf_path}")
    cmd = ['compressPDF', str(pdf_path)]
    run_command(cmd)

    home = Path.home()
    output_dir = home / "Documents" / "PDF"
    compressed_pdf_path = output_dir / pdf_path.name

    if not compressed_pdf_path.exists():
        console.print(f"[red]Error: Compressed PDF not found at expected location: {compressed_pdf_path}[/red]")
        return

    try:
        copy2(compressed_pdf_path, pdf_path)
        console.print(f"[green]Replaced original PDF with compressed version.[/green]")
    except Exception as e:
        console.print(f"[red]Error copying compressed PDF back to original location:[/] {e}")

def join_pdfs(pdfs, output_pdf):
    # Ensure output directory exists
    output_pdf.parent.mkdir(parents=True, exist_ok=True)

    if len(pdfs) == 1:
        console.print(f"[yellow]Moving {pdfs[0]} to final location[/yellow]")
        move(pdfs[0], output_pdf)
    else:
        console.print(f"[cyan]Joining PDFs into:[/] {output_pdf}")
        cmd = ['convert'] + [str(pdf) for pdf in pdfs] + [str(output_pdf)]
        run_command(cmd)

    # Clean up intermediate files
    for pdf in pdfs:
        try:
            if pdf.exists():
                os.remove(pdf)
                console.print(f"[green]Cleaned up intermediate PDF:[/] {pdf}")
        except Exception as e:
            console.print(f"[red]Error deleting PDF {pdf}:[/] {e}")

def main(input_folder):
    input_folder = Path(input_folder).resolve()
    if not input_folder.is_dir():
        console.print(f"[red]Input path {input_folder} is not a directory.[/red]")
        sys.exit(1)

    # Create output directory if needed
    output_dir = Path.home() / "Documents" / "PDF"
    output_dir.mkdir(parents=True, exist_ok=True)

    for root, dirs, files in track(os.walk(input_folder), description="Processing folders..."):
        root_path = Path(root)
        images = sorted([root_path / f for f in files if is_image_file(Path(f))])
        if not images:
            continue

        # Generate breadcrumb path name
        relative_path = root_path.relative_to(input_folder.parent)
        pdf_base_name = "_".join(relative_path.parts).replace(" ", "_")

        image_chunks = list(chunk_list(images, 15))
        generated_pdfs = []

        for idx, chunk in enumerate(image_chunks):
            temp_pdf = root_path / f".temp_{pdf_base_name}_{idx+1}.pdf"
            create_pdf_from_images(chunk, temp_pdf)
            compress_pdf(temp_pdf)
            generated_pdfs.append(temp_pdf)

        if generated_pdfs:
            final_pdf_name = f"{pdf_base_name}.pdf"
            final_pdf_path = output_dir / final_pdf_name
            join_pdfs(generated_pdfs, final_pdf_path)

            # Clean up images after successful PDF creation
            with console.status("[bold yellow]Deleting source images...[/bold yellow]") as status:
                for img in images:
                    try:
                        os.remove(img)
                        console.print(f"[green]Deleted source image:[/] {img}")
                    except Exception as e:
                        console.print(f"[red]Error deleting image {img}:[/] {e}")

    console.print(Panel("[bold green]All PDF processing completed![/bold green]"))

if __name__ == "__main__":
    if len(sys.argv) != 2:
        console.print("[red]Usage: create_pdfs.py <input_folder>[/red]")
        sys.exit(1)
    main(sys.argv[1])
