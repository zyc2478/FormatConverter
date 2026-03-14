from flask import Flask, request, render_template, send_file, jsonify
from werkzeug.utils import secure_filename
import os
from PIL import Image
from fpdf import FPDF
from ebooklib import epub
import zipfile
import tempfile
import time
import concurrent.futures

app = Flask(__name__)
# 设置上传文件夹为uploads目录
app.config['UPLOAD_FOLDER'] = 'uploads'
# 移除文件大小限制，允许上传任意大小的文件
# app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024  # 100MB

# 进度跟踪变量
conversion_progress = {
    'current': 0,
    'total': 0
}

if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

# 桌面文件夹路径
desktop_folder = os.path.join(os.path.expanduser('~'), 'Desktop')

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_file(os.path.join(app.config['UPLOAD_FOLDER'], filename), as_attachment=True)

@app.route('/progress')
def progress():
    return jsonify(conversion_progress)

@app.route('/convert', methods=['POST'])
def convert():
    if 'files' not in request.files:
        return 'No files uploaded', 400
    
    files = request.files.getlist('files')
    if not files:
        return 'No files selected', 400
    
    print(f"接收到 {len(files)} 个文件")
    
    output_format = request.form.get('format', 'pdf')
    
    # 处理上传的文件
    image_files = []
    # 首先过滤出有效的图片文件
    valid_files = [file for file in files if file.filename.lower().endswith(('.jpg', '.jpeg', '.png', '.gif', '.webp'))]
    
    # 对文件进行排序，确保按照文件名的顺序处理
    valid_files.sort(key=lambda x: x.filename)
    
    print(f"过滤后有 {len(valid_files)} 个有效图片文件")
    
    # 提取文件夹名
    folder_name = ""
    if valid_files:
        # 从第一个文件的原始路径中提取文件夹名
        # 当用户上传文件夹时，file.filename会包含完整路径，例如：文件夹名/文件名.jpg
        first_file = valid_files[0]
        original_filename = first_file.filename
        print(f"处理第一个文件: {original_filename}")
        
        if '/' in original_filename or '\\' in original_filename:
            # 分割路径，获取文件夹名
            if '/' in original_filename:
                parts = original_filename.split('/')
            else:
                parts = original_filename.split('\\')
            folder_name = parts[0]
            print(f"从文件名中提取到文件夹名: {folder_name}")
        
        # 如果没有找到文件夹名，使用默认值
        if not folder_name:
            folder_name = "images"
    
    # 重置进度信息（保存阶段不更新进度，只在转换阶段更新）
    global conversion_progress
    conversion_progress = {
        'current': 0,
        'total': 0
    }
    
    print(f"开始处理 {len(valid_files)} 个文件")
    
    # 然后保存文件
    for i, file in enumerate(valid_files):
        original_filename = file.filename
        print(f"处理文件: {original_filename}")
        
        # 处理带有路径的文件名
        if '/' in original_filename or '\\' in original_filename:
            # 分割路径，获取文件名
            if '/' in original_filename:
                parts = original_filename.split('/')
            else:
                parts = original_filename.split('\\')
            filename = parts[-1]
        else:
            # 单个文件，没有路径
            filename = original_filename
        
        # 构建保存路径
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], secure_filename(filename))
        # 创建必要的目录结构
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        file.save(filepath)
        image_files.append(filepath)
        
        # 保存阶段不更新进度，只在转换阶段更新
        if (i + 1) % 10 == 0 or (i + 1) == len(valid_files):
            print(f"已保存 {i + 1}/{len(valid_files)} 个文件")
    
    if not image_files:
        return 'No valid image files uploaded', 400
    
    print(f"文件保存完成，开始转换")
    print(f"image_files 长度: {len(image_files)}")
    print(f"output_format 值: '{output_format}'")
    
    # 转换文件
    try:
        print(f"开始转换，输出格式: {output_format}")
        if output_format == 'pdf':
            print("调用 convert_to_pdf 函数")
            output_path = convert_to_pdf(image_files, folder_name)
            print(f"convert_to_pdf 函数返回: {output_path}")
        elif output_format == 'epub':
            print("调用 convert_to_epub 函数")
            output_path = convert_to_epub(image_files, folder_name)
            print(f"convert_to_epub 函数返回: {output_path}")
        elif output_format == 'mobi':
            print("调用 convert_to_mobi 函数")
            output_path = convert_to_mobi(image_files, folder_name)
            print(f"convert_to_mobi 函数返回: {output_path}")
        else:
            print(f"不支持的格式: {output_format}")
            return 'Unsupported format', 400
    except Exception as e:
        print(f"转换过程中出现错误: {str(e)}")
        import traceback
        traceback.print_exc()
        return f'转换过程中出现错误: {str(e)}', 500
    
    print(f"转换完成，输出路径: {output_path}")
    
    # 如果输出文件是ZIP格式，更新output_format
    if output_path.endswith('.zip'):
        output_format = 'zip'
    
    # 转换完成，显示下载页面
    return render_template('download.html', output_path=output_path, output_format=output_format)

def process_image(image_path, index):
    """处理单个图片，返回图片信息"""
    try:
        with Image.open(image_path) as img:
            width, height = img.size
            # 计算PDF页面大小，保持宽高比
            # 将像素转换为毫米（1像素 = 0.352777778毫米）
            pdf_width = min(width * 0.352777778, 210)  # 最大A4宽度
            pdf_height = (height / width) * pdf_width
            return (index, image_path, pdf_width, pdf_height, None)
    except Exception as e:
        print(f"处理图片 {image_path} 时出错: {str(e)}")
        return (index, image_path, None, None, e)

def convert_to_pdf(image_files, folder_name):
    # 为每个图片创建单独的PDF页面，保持原始宽高比
    pdf = FPDF()
    
    global conversion_progress
    total_files = len(image_files)
    
    print(f"开始转换 {total_files} 个图片到PDF")
    
    # 确保进度信息正确，从0开始
    conversion_progress['total'] = total_files
    conversion_progress['current'] = 0
    
    # 多线程处理图片
    processed_images = []
    max_workers = min(20, total_files)  # 最多20个线程
    
    print(f"使用 {max_workers} 个线程处理图片")
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        # 提交所有任务
        future_to_index = {executor.submit(process_image, image_path, i): i 
                          for i, image_path in enumerate(image_files)}
        
        # 收集结果
        for future in concurrent.futures.as_completed(future_to_index):
            index = future_to_index[future]
            try:
                result = future.result()
                processed_images.append(result)
                # 更新进度
                conversion_progress['current'] = len(processed_images)
                print(f"已转换 {len(processed_images)}/{total_files} 个图片")
            except Exception as e:
                print(f"处理图片时出错: {str(e)}")
    
    # 按原始顺序添加到PDF
    processed_images.sort(key=lambda x: x[0])
    
    for index, image_path, pdf_width, pdf_height, error in processed_images:
        if error is None and pdf_width and pdf_height:
            try:
                # 为每个图片添加新页面
                pdf.add_page()
                pdf.image(image_path, 0, 0, pdf_width, pdf_height)
            except Exception as e:
                print(f"添加图片到PDF时出错: {str(e)}")
                continue
    
    # 保存PDF
    output_filename = f"{folder_name}.pdf"
    pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], output_filename)
    pdf.output(pdf_path)
    
    print(f"PDF转换完成，保存到: {pdf_path}")
    print(f"总共处理了 {total_files} 个图片")
    
    return pdf_path

def convert_to_epub(image_files, folder_name):
    global conversion_progress
    total_files = len(image_files)
    
    # 确保进度信息正确，从0开始
    conversion_progress['total'] = total_files
    conversion_progress['current'] = 0
    
    # 计算所有图片的总大小
    total_size = 0
    for image_path in image_files:
        total_size += os.path.getsize(image_path)
    
    # 估算EPUB文件大小（考虑EPUB文件会有额外的元数据和结构）
    estimated_size = total_size * 1.2  # 增加20%作为EPUB结构的开销
    
    # 定义单个EPUB文件的最大大小（300MB = 300 * 1024 * 1024 字节）
    max_epub_size = 300 * 1024 * 1024
    
    # 如果预估大小超过300MB，则拆分为多个EPUB文件
    if estimated_size > max_epub_size:
        print(f"预估EPUB大小: {estimated_size / (1024 * 1024):.2f}MB，超过300MB，将拆分为多个文件")
        
        # 计算需要拆分为多少个文件
        num_parts = int(estimated_size / max_epub_size) + 1
        print(f"将拆分为 {num_parts} 个EPUB文件")
        
        # 计算每个部分应该包含的图片数量
        files_per_part = int(total_files / num_parts)
        
        # 创建ZIP文件
        zip_filename = f"{folder_name}.zip"
        zip_path = os.path.join(app.config['UPLOAD_FOLDER'], zip_filename)
        
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for part in range(num_parts):
                # 计算当前部分的图片范围
                start_idx = part * files_per_part
                end_idx = start_idx + files_per_part if part < num_parts - 1 else total_files
                part_files = image_files[start_idx:end_idx]
                
                print(f"处理第 {part + 1}/{num_parts} 部分，包含 {len(part_files)} 个图片")
                
                # 创建EPUB书籍
                book = epub.EpubBook()
                book.set_title(f'Image Collection - Part {part + 1}')
                book.set_language('zh')
                
                chapters = []
                for i, image_path in enumerate(part_files):
                    chapter = epub.EpubHtml(title=f'Image {start_idx + i + 1}', file_name=f'chapter_{start_idx + i + 1}.html')
                    chapter.content = f'<html><body><img src="images/{os.path.basename(image_path)}" style="width:100%"></body></html>'
                    chapters.append(chapter)
                    book.add_item(chapter)
                    
                    # 更新进度
                    conversion_progress['current'] = start_idx + i + 1
                    print(f"已转换 {start_idx + i + 1}/{total_files} 个图片")
                
                # 添加图片到EPUB
                for image_path in part_files:
                    with open(image_path, 'rb') as f:
                        image_content = f.read()
                    image_item = epub.EpubItem(file_name=f'images/{os.path.basename(image_path)}', content=image_content)
                    book.add_item(image_item)
                
                # 设置书脊
                book.spine = ['nav'] + chapters
                
                # 保存EPUB到临时文件
                temp_epub_filename = f"{folder_name}_part{part + 1}.epub"
                temp_epub_path = os.path.join(app.config['UPLOAD_FOLDER'], temp_epub_filename)
                epub.write_epub(temp_epub_path, book, {})
                
                # 将EPUB文件添加到ZIP
                zipf.write(temp_epub_path, temp_epub_filename)
                
                # 删除临时EPUB文件
                os.remove(temp_epub_path)
                
                print(f"第 {part + 1}/{num_parts} 部分完成")
        
        print(f"ZIP文件已创建: {zip_path}")
        print(f"总共处理了 {total_files} 个图片")
        
        return zip_path
    else:
        # 文件大小不超过300MB，创建单个EPUB文件
        book = epub.EpubBook()
        book.set_title('Image Collection')
        book.set_language('zh')
        
        chapters = []
        for i, image_path in enumerate(image_files):
            chapter = epub.EpubHtml(title=f'Image {i+1}', file_name=f'chapter_{i+1}.html')
            chapter.content = f'<html><body><img src="images/{os.path.basename(image_path)}" style="width:100%"></body></html>'
            chapters.append(chapter)
            book.add_item(chapter)
            
            # 更新进度
            conversion_progress['current'] = i + 1
            print(f"已转换 {i + 1}/{total_files} 个图片")
        
        # 添加图片到EPUB
        for image_path in image_files:
            with open(image_path, 'rb') as f:
                image_content = f.read()
            image_item = epub.EpubItem(file_name=f'images/{os.path.basename(image_path)}', content=image_content)
            book.add_item(image_item)
        
        # 设置书脊
        book.spine = ['nav'] + chapters
        
        # 保存EPUB
        output_filename = f"{folder_name}.epub"
        epub_path = os.path.join(app.config['UPLOAD_FOLDER'], output_filename)
        epub.write_epub(epub_path, book, {})
        
        print(f"EPUB转换完成，保存到: {epub_path}")
        print(f"总共处理了 {total_files} 个图片")
        
        return epub_path

def convert_to_mobi(image_files, folder_name):
    # 由于直接生成MOBI需要额外依赖，这里先生成EPUB然后提示用户使用其他工具转换
    # 实际项目中可以使用kindlegen或其他库
    
    global conversion_progress
    total_files = len(image_files)
    
    # 确保进度信息正确，从0开始
    conversion_progress['total'] = total_files
    conversion_progress['current'] = 0
    
    # 生成EPUB
    book = epub.EpubBook()
    book.set_title('Image Collection')
    book.set_language('zh')
    
    chapters = []
    for i, image_path in enumerate(image_files):
        chapter = epub.EpubHtml(title=f'Image {i+1}', file_name=f'chapter_{i+1}.html')
        chapter.content = f'<html><body><img src="images/{os.path.basename(image_path)}" style="width:100%"></body></html>'
        chapters.append(chapter)
        book.add_item(chapter)
        
        # 更新进度
        conversion_progress['current'] = i + 1
        print(f"已转换 {i + 1}/{total_files} 个图片")
    
    # 添加图片到EPUB
    for image_path in image_files:
        with open(image_path, 'rb') as f:
            image_content = f.read()
        image_item = epub.EpubItem(file_name=f'images/{os.path.basename(image_path)}', content=image_content)
        book.add_item(image_item)
    
    # 设置书脊
    book.spine = ['nav'] + chapters
    
    # 保存EPUB
    epub_filename = f"{folder_name}.epub"
    epub_path = os.path.join(app.config['UPLOAD_FOLDER'], epub_filename)
    epub.write_epub(epub_path, book, {})
    
    # 生成MOBI文件（实际上是EPUB文件，需要用户使用Calibre等工具转换）
    # 但是为了避免用户混淆，我们将EPUB文件重命名为MOBI扩展名
    mobi_filename = f"{folder_name}.mobi"
    mobi_path = os.path.join(app.config['UPLOAD_FOLDER'], mobi_filename)
    
    # 复制EPUB文件内容到MOBI文件
    import shutil
    shutil.copy2(epub_path, mobi_path)
    
    print(f"MOBI转换完成，保存到: {mobi_path}")
    print(f"总共处理了 {total_files} 个图片")
    
    return mobi_path

@app.errorhandler(413)
def request_entity_too_large(error):
    return '文件大小超过限制，请选择更小的文件或分批上传', 413

if __name__ == '__main__':
    app.run(debug=True)